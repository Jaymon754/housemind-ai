"""Replay Beijing review probes against an isolated, unmetered in-process app.

From the project root: .venv/bin/python 02_项目源码/scripts/replay_beijing.py
The printed measures count cited sections and tool actions, not answer correctness.
"""
import argparse
import json
import logging
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def ask(client, question, **context):
    response = client.post("/api/agent/stream", json={
        "market": "beijing", "message": question, **context,
    })
    response.raise_for_status()
    calls, citations, text = [], [], []
    for frame in response.text.replace("\r\n", "\n").split("\n\n"):
        lines = frame.splitlines()
        event = next((line[6:].strip() for line in lines if line.startswith("event:")), "")
        if not event:
            continue
        data = json.loads("\n".join(line[5:].strip() for line in lines if line.startswith("data:")))
        if event == "tool_call":
            calls.append((data["name"], data["arguments"]))
        elif event == "tool_error":
            raise RuntimeError(data)
        elif event == "citations":
            citations = data
        elif event == "token":
            text.append(data["text"])
        elif event == "done":
            return data["conversation_id"], calls, citations, "".join(text)
    raise RuntimeError("SSE stream ended without done")


def audit(client):
    from backend.app.agent.beijing import SALE, RENT
    from backend.app.rag.engine import get_rag_service
    from ml.evaluate_beijing_rag import GOLD
    from scripts.check_review_release import CASE

    client.get("/api/ready").raise_for_status()
    for strategy in ("bm25", "hybrid"):
        hits = [0, 0, 0]
        for question, expected in GOLD:
            if expected is None:
                continue
            items = get_rag_service().search(question, top_k=3, category="beijing", strategy=strategy)
            keys = [(item["doc_id"], item["section"]) for item in items]
            for i in range(3):
                hits[i] += expected in keys[:i+1]
        print(strategy, "命中数 @1/@2/@3", hits)

    for label, context in [("空白北京会话", {}), ("逐题附望京房源", {"beijing": CASE})]:
        hits = unrelated = 0
        for question, expected in GOLD:
            _, calls, citations, answer = ask(client, question, **context)
            if expected is None:
                unrelated += any(name in (SALE, RENT) for name, _ in calls)
            elif expected[1] in [c["section"] for c in citations]:
                hits += 1
            else:
                print(label, "缺标注章节", question, [name for name, _ in calls], answer[:42].strip())
        print(label, "最终引用含标注章节", hits, "/16", "超纲题触发成交或租金工具", unrelated, "/4")

    for question in [
        "把面积改为120平，重新估值", "换成海淀区，估值多少？", "按2025年8月对比现在房价",
        "把月租改成8500，收益率呢？", "月租改为8500元，收益率呢？", "按9月回看租金",
        "这套现在值多少钱？", "北京明天会下雨吗？",
    ]:
        cid, _, _, _ = ask(client, "核对这套房的历史成交、月租与来源", beijing=CASE)
        _, calls, _, answer = ask(client, question, conversation_id=cid)
        fields = ["district", "area_sqm", "month", "monthly_rent_cny"]
        print(question, [(name, {k: args[k] for k in fields if k in args}) for name, args in calls])
        print(answer[:95].replace("\n", " "))


def audit_location(source):
    """Mask geography only at test time, for the model and its comparable baseline."""
    import numpy as np
    from backend.app.services.beijing_service import get_beijing_service
    from ml.beijing import feature_matrix, price_interval
    from ml.train_beijing import (
        CALIBRATION_START, TEST_START, calibrate_intervals, comparable_baseline, comparable_groups,
        features, interval_metrics, load_data,
    )

    frame, _ = load_data(source)
    service = get_beijing_service()
    groups = comparable_groups(frame)
    test = frame.loc[frame["sale_date"] >= TEST_START].copy()
    calibration = frame.loc[frame["sale_date"].between(CALIBRATION_START, TEST_START - 1)]
    truth = test["price"].to_numpy()
    for label, columns in [
        ("原记录", []), ("隐藏小区", ["community"]), ("仅行政区", ["business", "community"]),
    ]:
        masked = test.copy()
        masked_calibration = calibration.copy()
        for column in columns:
            masked[column] = None
            masked_calibration[column] = None
        values = features(masked, service.artifact["city_baseline"], service.geography)
        predictions = service.booster.predict(feature_matrix(values, nthread=4))
        bounds = price_interval(predictions, service.interval_policy)
        fallback = values["district_level"].to_numpy() * values["area_sqm"].to_numpy()
        baseline, _ = comparable_baseline(masked, groups, fallback)
        stats = interval_metrics(truth, predictions, *bounds)
        print(label, stats, "同信息基线 MAE（元）", round(float(np.abs(truth - baseline).mean()), 2))
        cal_values = features(masked_calibration, service.artifact["city_baseline"], service.geography)
        cal_predictions = service.booster.predict(feature_matrix(cal_values, nthread=4))
        policy, _ = calibrate_intervals(calibration["price"].to_numpy(), cal_predictions)
        adjusted = price_interval(predictions, policy)
        print(label, "按输入层级校准", interval_metrics(truth, predictions, *adjusted))


def main():
    from fastapi.testclient import TestClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="另做地理信息遮蔽实验，传入固定快照 SQLite 路径")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="housemind-audit-") as temp:
        os.environ.update(
            HOUSEMIND_RUNTIME_DIR=temp, DATABASE_URL=f"sqlite:///{Path(temp) / 'review.db'}",
            APP_ENV="development", DEEPSEEK_API_KEY="", VISION_API_KEY="",
            AGENT_RATE_LIMIT_PER_MINUTE="100",
        )
        from backend.main import app

        logging.disable(logging.INFO)
        with TestClient(app) as client:
            audit(client)
            if args.source:
                audit_location(args.source)


if __name__ == "__main__":
    main()
