from dataclasses import replace
import io
import json
import os
from pathlib import Path

from PIL import Image
import pytest

from backend.app.agent import beijing, auditor, fact_check, orchestrator
from scripts.check_audit import cases, example
from scripts.check_review_release import CASE
from scripts.frontend_bundle import ready, STAMP, fingerprint


def test_bundle_can_survive_retiming_but_not_edits(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets/demo.js").write_text("demo")
    (dist / "index.html").write_text("<html/>")
    source = tmp_path / "index.html"
    source.write_text("source")
    (dist / STAMP).write_text(fingerprint(tmp_path))
    os.utime(dist / "index.html", (1, 1))
    assert ready(tmp_path)
    source.write_text("changed")
    assert not ready(tmp_path)
    source.write_text("source")
    (dist / "assets/demo.js").unlink()
    assert not ready(tmp_path)


def test_four_audit_drafts_replay_and_do_not_silently_change():
    snapshot = json.loads((Path(__file__).parents[1] / "ml/audit_v18.json").read_bytes())
    assert snapshot["online"] and len(snapshot["trials"]) == 4
    for trial, (label, old, new, draft) in zip(snapshot["trials"], cases(snapshot["control"]), strict=True):
        assert (trial["case"], trial["original"], trial["replacement"]) == (label, old, new)
        assert len(trial["calls"]) == 1 and trial["calls"][0]["stage"] == "audit"
        assert bool(fact_check.check(draft, snapshot["evidence"])) == (label != "control")
        for finding in trial["audit"]["findings"]:
            assert finding["span"] in draft
    _, report, records, citations = example()
    safe = json.loads(auditor._evidence(records, citations))
    assert not fact_check.check(report, safe)
    assert fact_check.check(report.replace("元/㎡·月", "元/㎡·年"), safe)
    assert fact_check.check(report.replace("毛租金收益率", "净收益率"), safe)
    assert fact_check.check(report.replace("参考区间", "保证区间"), safe)


def test_minimal_audit_payload():
    _, _, records, citations = example()
    for r in records:
        r.update(summary="private-value")
        r["data"]["future_field"] = "private-value"
    assert "private-value" not in auditor._evidence(records, citations)
    with pytest.raises(ValueError):
        auditor._evidence([{"name": beijing.PHOTO, "data": {"image_id": "private-value"}}], [])


def _events(client, monkeypatch, **fields):
    monkeypatch.setattr(orchestrator, "settings", replace(orchestrator.settings, deepseek_api_key="test-only"))
    monkeypatch.setattr(beijing, "provider_plan", lambda _, __, plan: plan)
    monkeypatch.setattr(orchestrator.briefing, "arrange", lambda text, *_: (text, {"path": "local"}))
    monkeypatch.setattr(auditor, "available", lambda: True)
    monkeypatch.setattr(auditor, "audit_report", lambda *_: pytest.fail("不得发起远程复核"))
    response = client.post("/api/agent/stream", json={"market": "beijing", "beijing": CASE,
                          "message": "核对北京历史成交和租金", **fields}).raise_for_status()
    return [(e[7:], json.loads(d[6:])) for item in response.text.strip().split("\n\n") for e,d in [item.splitlines()]]


def test_local_picture_cannot_enter_report_audit(client, monkeypatch):
    f = io.BytesIO()
    Image.new("RGB", (160, 160), color="gray").save(f, format="JPEG")
    photo = client.post("/api/vision/upload", files={"file": ("demo.jpg", f.getvalue(), "image/jpeg")}).json()
    events = _events(client, monkeypatch, image_id=photo["image_id"])
    assert {beijing.SALE, beijing.RENT, beijing.PHOTO} <= {d["name"] for k,d in events if k == "tool_result"}
    assert events[-1][1]["audit"] is None
    assert "照片现场核验" in "".join(d["text"] for k,d in events if k == "token")
    assert all(d["stage"] != "audit" for k,d in events if k == "status")


def test_wrong_scope_never_published_even_with_online_planning(client, monkeypatch):
    original = beijing.report_for
    def wrong(*args):
        text, citations = original(*args)
        return text.replace("北京市住宅挂牌样本均值", "虚构签约金额"), citations
    monkeypatch.setattr(beijing, "report_for", wrong)
    events = _events(client, monkeypatch)
    text = "".join(d["text"] for k,d in events if k == "token")
    assert "虚构签约金额" not in text and "租金样本口径" in text
    assert events[-1][1]["ledger"] is None
    assert not any(k == "citations" and d for k,d in events)


def test_knowledge_scope_and_local_route_are_visible(client):
    for path in ["query", "search"]:
        req = client.post("/api/knowledge/" + path, json={"question": "北京今天签约的合同租金是多少？"}).json()
        assert req["retrieval"]["backend"] == "not-run" and not req["results"]
        req = client.post("/api/knowledge/" + path, json={"question": "历史成交估值的参考区间如何校准？"}).json()
        assert req["retrieval"]["backend"] in {"chromadb", "numpy-fallback"} and req["results"]
