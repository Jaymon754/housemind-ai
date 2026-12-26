"""Provider integration contracts. No external requests or real keys."""
from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from backend.app.core.config import settings
from backend.app.core.provider import collect_calls, complete
from backend.app.services import vision_service


def flash(**overrides):
    base = replace(settings, deepseek_model="deepseek-flash", deepseek_api_key="test-token",
                   deepseek_vision=True, deepseek_base_url="https://api.deepseek.com", vision_api_key="")
    return replace(base, **overrides)


def test_flash_key_never_forwarded_to_vision_endpoint():
    s = flash(vision_base_url="https://example.invalid/v1")
    assert s.active_vision_url == "https://api.deepseek.com" and s.active_vision_model == "deepseek-flash"
    assert s.active_vision_key == "test-token"
    dedicated = replace(s, vision_api_key="other")
    assert dedicated.active_vision_key == "other" and not dedicated.flash_vision
    for changes in [dict(deepseek_vision=False), dict(deepseek_model="deepseek-v4-pro"),
                    dict(deepseek_base_url="https://example.invalid"), dict(deepseek_api_key="")]:
        assert not flash(**changes).vision_remote_enabled


def test_previous_consent_not_transferred_to_another_model(client, monkeypatch):
    source = BytesIO()
    Image.new("RGB", (64, 64)).save(source, "JPEG")
    monkeypatch.setattr(vision_service, "settings", flash())
    uploaded = client.post("/api/vision/upload", files={"file": ("tiny.jpg", source.getvalue(), "image/jpeg")},
                           data={"remote_consent": "true"}).json()
    monkeypatch.setattr(vision_service, "settings", flash(vision_api_key="other", vision_model="alternate-provider"))
    monkeypatch.setattr(vision_service.VisionService, "_remote_analyze", lambda *_: pytest.fail("unexpected upload"))
    result = client.post("/api/vision/analyze", json={"image_id": uploaded["image_id"]}).json()
    assert result["mode"] == "local-vision" and not result["provider_calls"]


def stub(create):
    return SimpleNamespace(base_url="https://api.deepseek.com/",
                           chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


def test_billing_requires_complete_usage_and_correct_cache_accounting():
    def generate(**kwargs):
        assert kwargs["extra_body"]["thinking"] == {"type": "disabled"}
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=200, completion_tokens=50, total_tokens=250,
                                                     prompt_cache_hit_tokens=100))
    with collect_calls() as outer:
        complete(stub(generate), "planning", model="deepseek-flash", messages=["private input"])
        with collect_calls() as inner:
            complete(stub(lambda **_: SimpleNamespace()), "composition", model="deepseek-flash")
    assert len(outer) == 1 and outer[0]["tariff_cny"] == [0.000302, 0.000604]
    assert "private input" not in str(outer) and "tariff_cny" not in inner[0]
    assert inner[0]["total_tokens"] is None


def test_api_failure_keeps_only_the_error_class():
    def failing(**kwargs):
        error = RuntimeError("sensitive response")
        error.status_code = 402
        raise error
    with collect_calls() as logs, pytest.raises(RuntimeError):
        complete(stub(failing), "vision", model="deepseek-flash")
    assert logs[0]["result"] == "http_402"
    assert "sensitive" not in str(logs) and "tariff_cny" not in logs[0]


def test_demo_evidence_is_consistent_with_saved_source_files():
    import hashlib
    import json
    from pathlib import Path
    folder = Path(__file__).resolve().parents[1] / "ml"
    demo = json.loads((folder / "flash_review.json").read_text())
    paired = json.loads((folder / "evidence_online_report.json").read_text())
    assert demo["passed"] and demo["requests"] == 5 and demo["missing_usage"] == 0
    calls = [call for item in demo["steps"].values() for call in item["calls"]]
    assert demo["reported_tokens"] == sum(c["total_tokens"] for c in calls)
    assert paired["summary"]["sha256"] == hashlib.sha256((folder / "evidence_online_cases.json").read_bytes()).hexdigest()
    assert paired["summary"]["requests"] == len(paired["cases"]) * 2
    assert paired["summary"]["with"]["linked"] == sum(row["with"].get("linked", False) for row in paired["cases"])
