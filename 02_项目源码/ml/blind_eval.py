"""Two-stage evaluation. Prediction reads only questions. Score accepts a separate key afterwards."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

from backend.app.core.config import settings
from backend.app.core.provider import collect_calls
from backend.app.core.security import inspect_input
from backend.app.rag.engine import get_rag_service

MODELS = ("deepseek-flash", "deepseek-v4-pro")
REPEATS = 3
K = 4


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def save(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def validate_questions(rows):
    if not rows or len({row["id"] for row in rows}) != len(rows) or len({row["question"] for row in rows}) != len(rows):
        raise ValueError("问题和编号都应非空且不可重复")
    for row in rows:
        if (set(row) != {"id", "question", "panel"} or type(row["panel"]) is not bool
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,36}", row["id"]) or not 4 <= len(row["question"]) <= 180):
            raise ValueError("每题只能有编号、问题和入组选项")
        guard = inspect_input(row["question"], 180)
        if (not guard.allowed and row["panel"]) or guard.redactions or "sk-" in row["question"]:
            raise ValueError("题目未通过输入检查 " + row["id"])
    if sum(r["panel"] for r in rows) > 12:
        raise ValueError("在线子集最多 12 题")


def panel(rows):
    # Use the first item by seeded hash within distinct sections. No retrieval or answer used.
    chosen = []
    for group in ("beijing", "general", "near"):
        pool = sorted((row for row in rows if row["group"] == group),
                      key=lambda r: sha256(("housemind15/" + r["id"]).encode()).digest())
        keys = set()
        for row in pool:
            key = row.get("source") or row["id"]
            if key not in keys:
                keys.add(key)
                chosen.append(row["id"])
            if len(keys) == 4:
                break
        if len(keys) != 4:
            raise ValueError("抽样层不足")
    return set(chosen)


def freeze(source, out):
    labeled = json.loads(source.read_bytes())["items"]
    selected = panel(labeled)
    rows = [{"id": row["id"], "question": row["question"], "panel": row["id"] in selected} for row in labeled]
    validate_questions(rows)
    save(out, rows)


def path_summary(traces):
    counts = Counter(item["backend"] for item in traces.values())
    active = set(counts) - {"not-run"}
    backend = "mixed" if len(active) > 1 else next(iter(active), "not-run")
    return {"retrieval": backend, "backend_counts": dict(counts)}


def predict(source, out, online=False):
    if out.exists():
        raise ValueError("请选用新文件名，保留首跑记录")
    rows = json.loads(source.read_bytes())
    validate_questions(rows)
    if online and (not settings.llm_enabled or settings.deepseek_base_url != "https://api.deepseek.com"):
        raise ValueError("需要官方 DeepSeek 配置")
    rag = get_rag_service()
    report = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "questions_sha256": digest(source),
              "engine_sha256": digest(Path(__file__).parents[1]/"backend/app/rag/engine.py"),
              "corpus": rag._fingerprint(), "index_backend": rag.backend, "search_trace": {}, "top_k": K,
              "models": list(MODELS) if online else [], "rounds": REPEATS if online else 0,
              "blocked": [], "retrieved": {}, "trials": []}
    hits = {}
    for row in rows:
        trace = {"backend": "not-run"}
        report["search_trace"][row["id"]] = trace
        if not inspect_input(row["question"], 180).allowed:
            report["blocked"].append(row["id"])
            report["retrieved"][row["id"]] = []
            continue
        results = rag.search(row["question"], top_k=K, strategy="hybrid", trace=trace)
        hits[row["id"]] = results
        report["retrieved"][row["id"]] = [r["id"] for r in results]
    report.update(path_summary(report["search_trace"]))
    if online:
        selected = [row for row in rows if row["panel"]]
        consecutive = 0
        for rep in range(REPEATS):
            for index, row in enumerate(selected):
                results = hits[row["id"]]
                for model in (MODELS if (index+rep) % 2 == 0 else MODELS[::-1]):
                    trial = {"id": row["id"], "model": model, "round": rep+1, "quotes": []}
                    with collect_calls() as calls:
                        if not results:
                            trial["status"] = "empty_retrieval"
                        else:
                            try:
                                quotes = rag._llm_answer(row["question"], results, model=model)
                                trial["quotes"] = [{"source": results[i-1]["id"], "quote": q} for i, q in quotes]
                                trial["status"] = "quoted" if quotes else "abstained"
                            except Exception:
                                trial["status"] = "invalid" if calls and calls[-1]["result"] == "received" else "error"
                    trial["calls"] = calls
                    report["trials"].append(trial)
                    consecutive = consecutive+1 if trial["status"] == "error" else 0
                    if consecutive >= 3:
                        save(out, report)
                        raise ValueError("连续 3 次网络错误，已保留未完成记录")
            print("轮次完成", rep+1, flush=True)
    save(out, report)


def metric(rows):
    return {"n": len(rows), "top1": sum(r["rank"] == 1 for r in rows),
            "top4": sum(r["rank"] > 0 for r in rows),
            "mrr4": round(sum(1/r["rank"] for r in rows if r["rank"])/len(rows), 4) if rows else None}


def summarize_model(trials, panel_ids):
    actual = [(t["id"], t["round"]) for t in trials]
    if sorted(actual) != sorted((qid, r+1) for r in range(REPEATS) for qid in panel_ids):
        raise ValueError("不能将缺失或重复轮次计为完整实验")
    calls = [c for t in trials for c in t["calls"]]
    stability = []
    for qid in sorted(panel_ids):
        seq = [r for r in trials if r["id"] == qid]
        stability.append({"id": qid, "passes": sum(r["pass"] for r in seq),
                          "outcomes": [r["status"] for r in seq],
                          "same_quotes": len({json.dumps(r["quotes"], sort_keys=True) for r in seq}) == 1})
    return {"n": len(trials), "outcomes": dict(Counter(t["status"] for t in trials)),
            "round_passes": [sum(t["pass"] for t in trials if t["round"] == i+1) for i in range(REPEATS)],
            "supported": sum(t["supported"] for t in trials),
            "linked": sum(t["pass"] and t["supported"] for t in trials),
            "unsupported": sum(not t["supported"] for t in trials),
            "abstained": sum(t["pass"] and not t["supported"] for t in trials),
            "all_passed": sum(row["passes"] == REPEATS for row in stability),
            "unstable": sum(0 < row["passes"] < REPEATS for row in stability), "per_question": stability,
            "requests": len(calls), "median_ms": median(c["elapsed_ms"] for c in calls) if calls else None,
            "tokens": sum(c.get("total_tokens") or 0 for c in calls),
            "missing_usage": sum(c.get("total_tokens") is None for c in calls)}


def score(questions, prediction, key):
    public = json.loads(questions.read_bytes())
    validate_questions(public)
    rows = json.loads(key.read_bytes())["items"]
    pred = json.loads(prediction.read_bytes())
    rag = get_rag_service()
    if (pred["questions_sha256"] != digest(questions) or pred["corpus"] != rag._fingerprint()
            or pred["top_k"] != K or len(rows) != len(public)):
        raise ValueError("题集、语料版本或检索设置不一致")
    by_id = {row["id"]: row for row in rows}
    ids = {q["id"] for q in public}
    blocked = [q["id"] for q in public if not inspect_input(q["question"], 180).allowed]
    if ids != by_id.keys() or ids != pred["retrieved"].keys() or pred["blocked"] != blocked:
        raise ValueError("题号或拦截记录不完整")
    if any(pred["retrieved"][qid] for qid in blocked):
        raise ValueError("拦截题不得产生检索结果")
    if "search_trace" in pred:
        traces = pred["search_trace"]
        if traces.keys() != ids or any(pred.get(k) != v for k, v in path_summary(traces).items()):
            raise ValueError("逐题检索路径与汇总不一致")
        for qid, trace in traces.items():
            backend = trace["backend"]
            if (backend not in {"not-run", "chromadb", "numpy-fallback"}
                    or (backend == "not-run" and pred["retrieved"][qid])
                    or (qid in blocked and backend != "not-run")
                    or (backend == "numpy-fallback") != bool(trace.get("fallback_reason"))):
                raise ValueError("检索路径与结果不符")
    if pred["models"] not in ([], list(MODELS)) or pred["rounds"] != (REPEATS if pred["models"] else 0):
        raise ValueError("模型或轮次不符")
    chunks = {c.id: c.content.partition("\n\n")[2] for c in rag.chunks}
    ranks, negative = [], []
    for item in public:
        qid = item["id"]
        row, results = by_id[qid], pred["retrieved"][qid]
        if row.get("question", item["question"]) != item["question"]:
            raise ValueError("编号与原题不对应")
        if len(set(results)) != len(results) or len(results) > K or not set(results) <= chunks.keys():
            raise ValueError("无效的检索记录")
        if row["source"] is None and row["fact"] is None:
            negative.append({"id": qid, "group": row.get("group", "external"), "no_hit": not results})
            continue
        if not row["fact"] or row["fact"] not in chunks[row["source"]]:
            raise ValueError("答案短语必须逐字存在于目标原文 " + qid)
        ranks.append({"id": qid, "group": row.get("group", "external"),
                      "rank": results.index(row["source"])+1 if row["source"] in results else 0,
                      "echo": row["fact"] in item["question"]})
    panel_ids = {r["id"] for r in public if r["panel"]}
    for trial in pred["trials"]:
        row = by_id[trial["id"]]
        status, calls = trial["status"], trial["calls"]
        has_hits = bool(pred["retrieved"][trial["id"]])
        if (trial["id"] not in panel_ids or trial["model"] not in pred["models"]
                or type(trial["round"]) is not int
                or status not in {"quoted", "empty_retrieval", "abstained", "invalid", "error"}
                or bool(trial["quotes"]) != (status == "quoted")
                or (status == "empty_retrieval") == has_hits
                or (status == "empty_retrieval" and calls)
                or len(calls) > 1 or len(trial["quotes"]) > 4
                or any(c["model"] != trial["model"] or c["stage"] != "rag" for c in calls)
                or (status in {"quoted", "abstained"} and (len(calls) != 1 or calls[0]["result"] != "received"))):
            raise ValueError("调用记录与答案状态不一致")
        trial["supported"] = row["source"] is not None
        for q in trial["quotes"]:
            if not 16 <= len(q["quote"].strip()) <= 240 or q["source"] not in pred["retrieved"][row["id"]] or q["quote"] not in re.sub(r"\s+", " ", chunks[q["source"]]):
                raise ValueError("记录与原文不一致")
        if trial["supported"]:
            trial["pass"] = trial["status"] == "quoted" and any(
                q["source"] == row["source"] and row["fact"] in q["quote"] for q in trial["quotes"])
        else:
            trial["pass"] = trial["status"] in {"abstained", "empty_retrieval"} and not trial["quotes"]
    return {"questions_sha256": digest(questions), "key_sha256": digest(key), "predictions_sha256": digest(prediction),
            **({"backend_counts": pred["backend_counts"]} if "search_trace" in pred else {}),
            "n": len(rows), "retrieval": metric(ranks),
            "non_echo": metric([r for r in ranks if not r["echo"]]),
            "groups": {g: metric([r for r in ranks if r["group"] == g]) for g in sorted({r["group"] for r in ranks})},
            "negative": negative, "ranks": ranks,
            "models": {m: summarize_model([t for t in pred["trials"] if t["model"] == m], panel_ids)
                       for m in pred["models"]}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze", "predict", "score", "catalog"))
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--online", action="store_true", help="真实计费，最多 72 次短请求")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.key, args.out)
    elif args.command == "predict":
        predict(args.questions, args.out, args.online)
    elif args.command == "score":
        save(args.out, score(args.questions, args.predictions, args.key))
    else:
        save(args.out, [{"id": c.id, "section": c.section, "doc": c.doc_id, "text": c.content.partition("\n\n")[2]}
                        for c in get_rag_service().chunks])
