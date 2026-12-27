"""Offline checks for the clarification path and the two kinds of model call."""
import json

import pytest

from backend.app.agent import beijing
from scripts.check_explore import check_decisions
from scripts.check_review_release import CASE


def test_business_reply_rebinds_case_and_invalidates_only_changed_community():
    original = {**CASE, "business": "国贸", "community": "原小区"}
    turn = beijing.resolve_turn("请把商圈改为 望京。", None, original)
    assert turn.intent == "sale"
    assert turn.remembered == {**original, "business": "望京", "community": None}
    assert "清除原小区" in turn.notice
    assert original["community"] == "原小区"
    unchanged = {**CASE, "community": "保留小区"}
    assert beijing.resolve_turn("商圈改为望京", None, unchanged).remembered == unchanged
    assert beijing.resolve_turn("商圈是什么意思？", None, original).intent == "knowledge"


@pytest.mark.parametrize("message", ["商圈改为", "商圈改为不存在的商圈", "商圈改为中关村",
                                    "商圈改为望京，面积改为100平", "换成海淀区，商圈改为中关村"])
def test_invalid_or_cross_district_business_change_runs_no_tools(message):
    previous = {**CASE, "business": None}
    turn = beijing.resolve_turn(message, None, previous)
    assert turn.intent == "clarify" and turn.remembered == previous
    assert not beijing.plan_for(turn, message)


def test_business_edit_keeps_time_and_location_guards(monkeypatch):
    assert beijing.resolve_turn("商圈改为望京", None, None, force_beijing=True).intent == "clarify"
    assert beijing.resolve_turn("商圈改为望京，查现在的房价", None, CASE).intent == "blocked"

    def unavailable():
        raise beijing.BeijingModelUnavailable()

    monkeypatch.setattr(beijing, "get_beijing_service", unavailable)
    turn = beijing.resolve_turn("商圈改为望京", None, CASE)
    assert turn.intent == "clarify" and turn.remembered == CASE


def test_business_followup_reaches_estimate_and_next_turn(client):
    def stream(**data):
        response = client.post("/api/agent/stream", json={"market": "beijing", **data})
        response.raise_for_status()
        return [(block.splitlines()[0][7:], json.loads(block.splitlines()[1][6:]))
                for block in response.text.strip().split("\n\n")]

    initial = stream(message="这套房该先核对哪一项？", beijing={**CASE, "business": None})
    conv = next(item["conversation_id"] for event, item in initial if event == "done")
    scoped = stream(message="商圈改为望京", conversation_id=conv)
    sale = next(item for event, item in scoped if event == "tool_result" and item["name"] == beijing.SALE)
    assert sale["data"]["reliability"]["location_scope"] == "business"
    changed = stream(message="面积改为100平", conversation_id=conv)
    context = next(item["beijing"] for event, item in changed if event == "meta")
    assert context["business"] == "望京" and context["area_sqm"] == 100


def test_audit_is_separate_from_post_tool_decision():
    decision = {"stage": "review", "result": "received"}
    audit = {"stage": "audit", "result": "received"}
    log = {"mode": "beijing-deepseek", "calls": [decision, audit]}
    note = "已有样本 → 结束核验"
    meta = {"reviews": [note], "audit": {"verdict": "pass"}}
    assert check_decisions(log, note, [beijing.SALE], meta)
    assert log["audit_requests"] == 1 and log["audit_verdict"] == "pass"
    assert not check_decisions({**log, "calls": [audit]}, note, [beijing.SALE], meta)
