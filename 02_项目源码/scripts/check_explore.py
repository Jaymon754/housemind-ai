"""Explicit online opt-in, isolated DB, fixed public demonstration cases only."""
import argparse
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.verify_deepseek import agent
from scripts.check_review_release import CASE


def check_decisions(log, text, results, meta):
    """Count post-tool decisions separately from the optional final report audit."""
    decisions = [c for c in log["calls"] if c["stage"] == "review"]
    audits = [c for c in log["calls"] if c["stage"] == "audit"]
    reviews = meta.get("reviews", [])
    log.update(reviews=reviews, checks=meta.get("checks", []), audit_requests=len(audits),
               audit_verdict=(meta.get("audit") or {}).get("verdict"))
    return (log["mode"] == "beijing-deepseek" and 1 <= len(results) <= 3
            and 1 <= len(reviews) <= 2 and all(r in text and "→" in r for r in reviews)
            and len(reviews) == len(decisions) and all(c["result"] == "received" for c in decisions))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--online", action="store_true", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("请保留旧记录，选择新文件名")
    logging.disable(logging.CRITICAL)
    with TemporaryDirectory(prefix="hm-review-") as tmp:
        os.environ.update(HOUSEMIND_RUNTIME_DIR=tmp, DATABASE_URL=f"sqlite:///{tmp}/review.sqlite", APP_ENV="development")
        from fastapi.testclient import TestClient
        from backend.main import app
        from backend.app.core.config import settings
        if not settings.llm_enabled or settings.deepseek_base_url != "https://api.deepseek.com" or settings.deepseek_model != "deepseek-flash":
            parser.error("需要官方 Flash 配置")
        prompt = "这套房该先核对哪一项？"
        report = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "version": settings.app_version,
                  "prompt": prompt, "steps": {}, "passed": False}
        try:
            with TestClient(app) as client:
                for scope, case in [("district", {k:v for k,v in CASE.items() if k != "business"}), ("business", CASE)]:
                    conv, text, results, log = agent(client, report, scope, prompt, beijing=case)
                    meta = client.get("/api/agent/conversations/" + conv).json()["messages"][-1]["meta"]
                    log["passed"] = check_decisions(log, text, results, meta)
            report["passed"] = all(s["passed"] for s in report["steps"].values())
        finally:
            with args.out.open("x", encoding="utf8") as f:
                json.dump(report, f, indent=2, ensure_ascii=False)
                f.write("\n")
        print("逐步核验", report["passed"])
        if not report["passed"]:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
