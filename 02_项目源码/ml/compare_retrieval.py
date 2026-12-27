"""Offline retrieval replay. No provider client, no online answer reuse or new model scores."""
from __future__ import annotations

import argparse
from collections import Counter
from copy import copy
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path

from backend.app.rag.engine import embed, get_rag_service
from ml.blind_eval import K, digest, predict, save, score

ML = Path(__file__).resolve().parent
QUESTIONS = ML / "questions_v15.json"
KEY = ML / "challenge_v15.json"
HISTORY = ML / "predictions_v15.json"
HISTORY_SCORE = ML / "report_v15.json"


def replay_numpy(public):
    """Run the previous full-vector path without changing the live service or index."""
    service = copy(get_rag_service())
    service.collection = None
    service._vector_counts = Counter()
    return {
        q["id"]: [hit["id"] for hit in service.search(q["question"], top_k=K, strategy="hybrid")]
        for q in public
    }


def legacy_probe():
    """Check the previous include list on the installed Chroma, without retaining raw errors."""
    collection = get_rag_service().collection
    if collection is None:
        return "index-unavailable"
    try:
        collection.query(query_embeddings=[embed("北京挂牌租金").tolist()], n_results=1, include=["distances", "ids"])
    except Exception as exc:
        return type(exc).__name__
    return "accepted"


def compare(predictions):
    public = json.loads(QUESTIONS.read_bytes())
    older = json.loads(HISTORY.read_bytes())
    historical = score(QUESTIONS, HISTORY, KEY)
    if historical != json.loads(HISTORY_SCORE.read_bytes()):
        raise ValueError("历史成绩与记录不一致")
    current = json.loads(predictions.read_bytes())
    if current["models"] or current["trials"]:
        raise ValueError("本次对照只接受离线检索结果")
    report = score(QUESTIONS, predictions, KEY)
    numpy_ids = replay_numpy(public)
    panel = {q["id"] for q in public if q["panel"]}
    changes = []
    for q in public:
        qid = q["id"]
        old_ids, new_ids = older["retrieved"][qid], current["retrieved"][qid]
        if old_ids != new_ids:
            changes.append({"id": qid, "panel": qid in panel, "before": old_ids, "after": new_ids})
    try:
        chroma_version = version("chromadb")
    except PackageNotFoundError:
        chroma_version = None
    return {
        "scope": "仅离线复跑检索。旧记录的 retrieval 只表示索引初始化，未记录逐次使用的向量后端。"
                 "旧参数探针与 NumPy 对照用于复核原因，不能充当历史请求日志。未重新调用在线模型。",
        "questions_sha256": digest(QUESTIONS), "corpus": current["corpus"],
        "chromadb_version": chroma_version,
        "historical": {
            "engine_sha256": older["engine_sha256"], "predictions_sha256": digest(HISTORY),
            "index_backend": older["retrieval"], "legacy_include_probe": legacy_probe(),
            "numpy_replay_mismatches": [k for k, v in numpy_ids.items() if older["retrieved"][k] != v],
            "retrieval": historical["retrieval"],
            "no_hit": sum(r["no_hit"] for r in historical["negative"]),
            "online_requests": sum(len(t["calls"]) for t in older["trials"]),
            "empty_trials_without_call": sum(t["status"] == "empty_retrieval" for t in older["trials"]),
        },
        "offline": {
            "engine_sha256": current["engine_sha256"], "predictions_sha256": digest(predictions),
            "backend_counts": report["backend_counts"], "retrieval": report["retrieval"],
            "no_hit": sum(r["no_hit"] for r in report["negative"]), "online_requests": 0,
        },
        "questions": len(public), "panel_questions": len(panel),
        "changed_panel_questions": sum(c["panel"] for c in changes), "changes": changes,
    }


def main(out_dir):
    out_dir.mkdir(exist_ok=True, parents=True)
    predictions, report, comparison = [out_dir / f"{name}_v18.json" for name in ("predictions", "report", "comparison")]
    if any(path.exists() for path in (predictions, report, comparison)):
        raise FileExistsError("请选择未保存过本次结果的输出目录")
    predict(QUESTIONS, predictions, online=False)
    save(report, score(QUESTIONS, predictions, KEY))
    result = compare(predictions)
    save(comparison, result)
    print(result["offline"], "changed", len(result["changes"]), "panel", result["changed_panel_questions"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, required=True)
    main(parser.parse_args().out_dir)
