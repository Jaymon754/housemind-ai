"""Controlled draft test, with the same public example and no user session or photo."""
import argparse
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.check_review_release import CASE


def example():
    from backend.app.agent import beijing
    from backend.app.agent.tools import execute_tool
    from backend.app.schemas.requests import BeijingValuationRequest

    prompt = "核对北京朝阳望京这套两居的历史成交和租金。"
    turn = beijing.resolve_turn(prompt, BeijingValuationRequest(**CASE), None)
    plan = [step for step in beijing.plan_for(turn, prompt) if step["name"] in (beijing.SALE, beijing.RENT)]
    records = [{"name": step["name"], "arguments": step["args"],
                "data": execute_tool(step["name"], step["args"])["data"]} for step in plan]
    report, citations = beijing.report_for(records, turn, plan)
    return prompt, report, records, citations


def cases(draft):
    changes = [("control", "", ""), ("amount", "473.4 万元", "973.4 万元"),
               ("period", "2025-08", "2026-03"), ("scope", "北京市住宅挂牌样本均值", "望京小区合同租金均值")]
    for label, old, new in changes:
        if old and draft.count(old) != 1:
            raise ValueError("示例口径有变化，需重新确认对照条件")
        yield label, old, new, draft.replace(old, new, 1) if old else draft


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true", help="仅向官方 Pro 发送四份固定样稿，真实计费")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("请保留首测文件")
    logging.disable(logging.CRITICAL)
    with TemporaryDirectory(prefix="hm-audit-") as tmp:
        os.environ.update(HOUSEMIND_RUNTIME_DIR=tmp, DATABASE_URL=f"sqlite:///{tmp}/audit.db")
        if not args.online:
            os.environ["DEEPSEEK_API_KEY"] = ""
        from backend.app.agent import auditor
        from backend.app.core.config import settings
        from backend.app.core.provider import collect_calls
        if args.online and not (auditor.available() and settings.deepseek_audit_model == "deepseek-v4-pro"):
            parser.error("需要官方 DeepSeek V4 Pro 配置")
        prompt, draft, records, citations = example()
        trials = list(cases(draft))
        data = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": settings.app_version,
                "online": args.online, "prompt": prompt, "control": draft,
                "evidence": json.loads(auditor._evidence(records, citations)), "trials": []}
        for label, old, new, text in trials:
            row = {"case": label, "original": old, "replacement": new}
            data["trials"].append(row)
            if not args.online:
                continue
            with collect_calls() as calls:
                try:
                    result = auditor.audit_report(prompt, text, records, citations)
                    row["audit"] = result
                    row["located"] = (any(new in item["span"] for item in result["findings"]) if new else None)
                except Exception as exc:
                    row["unavailable"] = type(exc).__name__
                row["calls"] = calls
            if any(c["result"] != "received" for c in calls):
                break
        with args.out.open("x", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
        print([(r["case"], r.get("audit", {}).get("verdict"), r.get("located")) for r in data["trials"]])


if __name__ == "__main__":
    main()
