import json
from dataclasses import replace
from types import SimpleNamespace

import openai
import pytest

from backend.app.agent import auditor, beijing, orchestrator

REPORT = "### 历史成交估值\n\n望京历史估值 473.39 万元，区间为 373.35–574.44 万元。\n\n### 租金参照\n\n全市挂牌均值折算月租 7,632.90 元。"


class _DummyClient:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def _install(monkeypatch, content: str):
    monkeypatch.setattr(openai, "OpenAI", lambda **_: _DummyClient())
    monkeypatch.setattr(auditor, "complete", lambda *_, **__: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
    ))


def test_audit_returns_literal_finding_and_drops_invented_span(monkeypatch):
    _install(monkeypatch, json.dumps({
        "verdict": "flag",
        "findings": [
            {"span": "全市挂牌均值折算月租 7,632.90 元", "kind": "assumption", "note": "未标明这是城市挂牌样本假设。"},
            {"span": "报告中不存在的句子", "kind": "unsupported", "note": "不应被接受。"},
        ],
    }, ensure_ascii=False))
    result = auditor.audit_report("看看租金", REPORT, [], [])
    assert result["verdict"] == "flag" and len(result["findings"]) == 1
    assert result["findings"][0]["kind"] == "assumption"


def test_audit_rejects_nonlocatable_finding(monkeypatch):
    _install(monkeypatch, json.dumps({
        "verdict": "flag",
        "findings": [{"span": "报告里没有的句子", "kind": "unsupported", "note": "伪造片段。"}],
    }, ensure_ascii=False))
    with pytest.raises(ValueError, match="没有给出可定位"):
        auditor.audit_report("看看租金", REPORT, [], [])


def test_online_review_reports_audit_in_done_event(client, monkeypatch):
    monkeypatch.setattr(orchestrator, "settings", replace(orchestrator.settings, deepseek_api_key="test-only"))
    monkeypatch.setattr(beijing, "provider_plan", lambda _, __, plan: plan)
    monkeypatch.setattr(orchestrator.briefing, "arrange", lambda text, *_: (text, {"path": "local"}))
    monkeypatch.setattr(auditor, "available", lambda: True)
    observed = {}

    def fake_audit(question, report, records, citations):
        observed["question"] = question
        return {"model": "deepseek-v4-pro", "verdict": "pass", "findings": [], "elapsed_ms": 9}

    monkeypatch.setattr(auditor, "audit_report", fake_audit)
    response = client.post("/api/agent/stream", json={
        "message": "核对北京朝阳望京 90㎡两室 2025-08 的成交、租金和来源。",
        "beijing": {
            "district": "朝阳", "business": "望京", "area_sqm": 90, "rooms": 2, "halls": 1,
            "floor_band": 2, "orientation": 1, "month": "2025-08", "asking_price_cny": 5000000,
        },
    })
    events = []
    for block in response.text.strip().split("\n\n"):
        lines = block.splitlines()
        if len(lines) == 2 and lines[0].startswith("event: ") and lines[1].startswith("data: "):
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    done = next(data for event, data in events if event == "done")
    assert done["mode"] == "beijing-deepseek"
    assert done["audit"] == {"model": "deepseek-v4-pro", "verdict": "pass", "findings": [], "elapsed_ms": 9}
    assert observed["question"].startswith("核对北京")
