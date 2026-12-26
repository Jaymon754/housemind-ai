"""Metered end-to-end review against the local FastAPI app and official DeepSeek."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLE = "94d87cb43690c0a0e1ccc9f2f569bd2f5b0f50c42f1b1baf34fd1b2f81803c2a"


class ReviewError(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise ReviewError(reason)


def agent(client, report, label, prompt, **params):
    response = client.post("/api/agent/stream", json={"market": "beijing", "message": prompt, **params})
    response.raise_for_status()
    events = [(e[7:], json.loads(d[6:])) for block in response.text.strip().split("\n\n") if block
              for e, d in [block.splitlines()]]
    require(events[-1][0] == "done", "缺少 SSE 完成确认")
    done = events[-1][1]
    text = "".join(item["text"] for kind, item in events if kind == "token")
    results = {item["name"]: item["data"] for kind, item in events if kind == "tool_result"}
    citations = next((item for kind, item in events if kind == "citations"), [])
    history = client.get("/api/agent/conversations/" + done["conversation_id"]).raise_for_status().json()["messages"][-1]
    meta = history["meta"]
    log = {"mode": done["mode"], "tools": list(results), "citations": len(citations),
           "composition": done["composition"]["path"], "calls": done["provider_calls"]}
    report["steps"][label] = log
    require(text == history["content"] and citations == meta["citations"] and meta["provider_calls"] == log["calls"],
            "历史记录与 SSE 内容不一致")
    require(not any(kind == "tool_error" for kind, _ in events), "工具执行失败")
    return done["conversation_id"], text, results, log


def run(client, report, args):
    from scripts.check_review_release import CASE
    from backend.app.agent.beijing import SALE, RENT, KNOWLEDGE
    steps = report["steps"]
    conv, text, data, overview = agent(client, report, "overview",
        "核对这个北京历史案例的成交、租金和来源，说明区间与可比证据。", beijing=CASE)
    require(overview["mode"] == "beijing-deepseek" and overview["composition"] == "deepseek",
            "工具规划或正文编排回退")
    require(set(data) == {SALE, RENT, KNOWLEDGE} and overview["citations"] >= 3 and "下一步" in text,
            "缺少证据或复核行动")
    estimate = data[SALE]["estimate"]
    explanation = data[SALE]["explanation"]
    diff = abs(estimate["value_cny"] - explanation["base_cny"] - sum(c["amount_cny"] for c in explanation["contributions"]))
    overview.update(estimate_cny=estimate["value_cny"], interval_cny=[estimate["low_cny"], estimate["high_cny"]],
                    shap_error_cny=round(diff, 2))
    require(diff < 15 and estimate["low_cny"] < estimate["value_cny"] < estimate["high_cny"], "估值核验异常")
    if args.overview_only:
        return
    _, text, data, rent = agent(client, report, "follow_up", "把月租改为8000元，看看收益率", conversation_id=conv)
    require(rent["mode"] == "beijing-deepseek" and set(data) == {RENT}, "改租金未只执行租赁工具")
    rent["gross_yield_pct"] = data[RENT]["gross_yield_pct"]
    require(rent["gross_yield_pct"] == 1.92 and "1.92%" in text, "改租金后计算异常")
    _, text, data, guard = agent(client, report, "current_price", "这套现在能卖多少钱？", conversation_id=conv)
    require(not guard["calls"] and not {SALE, RENT}.intersection(data) and "当前" in text, "现价越界未阻断")
    for key, question in [("reject", "北京本周上映的电影有哪些？"), ("rag", "北京毛租金收益率会扣除空置和维修成本吗？")]:
        result = client.post("/api/knowledge/query", json={"category": "beijing", "question": question}).raise_for_status().json()
        steps[key] = {"mode": result["mode"], "calls": result["provider_calls"], "citations": len(result["citations"])}
        if key == "reject":
            require(result["mode"] == "local-no-evidence" and not result["provider_calls"], "缺证据时仍请求外部服务")
        else:
            require(result["mode"] == "deepseek-verified" and "不扣除空置" in result["answer"]
                    and any(c["section"] == "毛租金收益率" for c in result["citations"]), "在线 RAG 未通过原文校验")
    if args.vision_demo:
        sample = (ROOT / "frontend/public/demo/interior.jpg").read_bytes()
        require(hashlib.sha256(sample).hexdigest() == SAMPLE, "内置图片已更换，停止外发")
        for allowed in (False, True):
            upload = client.post("/api/vision/upload", files={"file": ("demo.jpg", sample, "image/jpeg")},
                                 data={"remote_consent": str(allowed).lower()}).raise_for_status().json()
            body = {"image_id": upload["image_id"]}
            result = client.post("/api/vision/analyze", json=body).raise_for_status().json()
            steps["vision" if allowed else "no_consent"] = {
                "mode": result["mode"], "observations": len(result["semantic"].get("observations", [])),
                "calls": result["provider_calls"],
            }
            if allowed and result["mode"] == "remote-vision":
                steps["vision"]["questions"] = len(result["semantic"]["questions_for_viewing"])
                steps["vision"]["living_room"] = "客厅" in result["semantic"]["room_type"]
                require(steps["vision"]["living_room"] and steps["vision"]["questions"] > 0, "示例客厅的语义输出缺失")
            require(result["mode"] == ("remote-vision" if allowed else "local-vision"), "视觉执行模式异常")
            require(bool(result["provider_calls"]) == allowed and result["semantic"].get("observations"), "观察或授权验证失败")
            client.delete("/api/vision/images/" + body["image_id"]).raise_for_status()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", required=True, help="允许计费的文本请求")
    parser.add_argument("--overview-only", action="store_true")
    parser.add_argument("--vision-demo", action="store_true", help="另允许发送项目内置客厅图")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    with TemporaryDirectory(prefix="hm-online-") as tmp:
        os.environ.update(HOUSEMIND_RUNTIME_DIR=tmp, DATABASE_URL=f"sqlite:///{tmp}/review.sqlite", APP_ENV="development")
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.app.core.config import settings
        if not settings.llm_enabled or settings.deepseek_base_url != "https://api.deepseek.com" or settings.deepseek_model != "deepseek-flash":
            parser.error("请检查 DeepSeek 官方地址、Flash 模型与本机密钥")
        if args.vision_demo and not settings.flash_vision:
            parser.error("仅允许使用明确启用的 DeepSeek Flash 样图联测")
        report = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": settings.app_version,
                  "model": settings.deepseek_model, "steps": {}, "passed": False}
        try:
            with TestClient(app) as client:
                run(client, report, args)
            report["passed"] = True
        except Exception as exc:
            print("未通过", str(exc) if isinstance(exc, ReviewError) else type(exc).__name__, file=sys.stderr)
        calls = [call for step in report["steps"].values() for call in step["calls"]]
        report["requests"] = len(calls)
        report["reported_tokens"] = sum(call.get("total_tokens") or 0 for call in calls)
        report["missing_usage"] = sum(call.get("total_tokens") is None for call in calls)
        if calls and all(call.get("tariff_cny") for call in calls):
            report["tariff_cny"] = [round(sum(c["tariff_cny"][i] for c in calls), 8) for i in range(2)]
        if report["passed"]:
            expected = ["planning", "composition"]
            if not args.overview_only:
                expected += ["planning", "rag"] + (["vision"] if args.vision_demo else [])
            report["passed"] = ([call["stage"] for call in calls] == expected
                                and all(c["result"] == "received" and c.get("total_tokens") for c in calls))
        output = json.dumps(report, ensure_ascii=False, indent=2)
        print(output)
        if args.out:
            args.out.write_text(output+"\n", encoding="utf-8")
        return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
