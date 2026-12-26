from __future__ import annotations

import io
import json
from dataclasses import replace

from fastapi.testclient import TestClient
from PIL import Image

from backend.app.services import vision_service
from backend.main import app


def _image() -> tuple:
    content = io.BytesIO()
    Image.new("RGB", (64, 64), (180, 160, 130)).save(content, format="JPEG")
    return ("sample.jpg", content.getvalue(), "image/jpeg")


def test_visitors_only_see_their_own_reports_conversation_and_image(client):
    report = client.post("/api/reports", json={"kind": "valuation", "title": "访问权限测试", "payload": {"currency": "CNY"}})
    assert report.status_code in {200, 201}
    report_id = report.json()["id"]
    upload = client.post("/api/vision/upload", files={"file": _image()})
    assert upload.status_code == 200
    image_id = upload.json()["image_id"]
    with client.stream("POST", "/api/agent/stream", json={
        "message": "北京首购者应怎样看成交资料和挂牌租金？", "market": "beijing",
    }) as stream:
        assert stream.status_code == 200
        assert "no-transform" in stream.headers["Cache-Control"]
        meta_line = next(line for line in stream.iter_lines() if line.startswith("data: "))
        conversation_id = json.loads(meta_line[6:])["conversation_id"]

    assert client.get(f"/api/reports/{report_id}").status_code == 200
    assert client.get(f"/api/agent/conversations/{conversation_id}").status_code == 200
    assert client.get(f"/api/vision/images/{image_id}").status_code == 200
    other = TestClient(app)
    try:
        reports = other.get("/api/reports")
        assert reports.json()["items"] == []
        assert "httponly" in reports.headers["set-cookie"].lower()
        assert "samesite=lax" in reports.headers["set-cookie"].lower()
        assert other.get(f"/api/reports/{report_id}").status_code == 404
        assert other.get("/api/agent/conversations").json()["items"] == []
        assert other.get(f"/api/agent/conversations/{conversation_id}").status_code == 404
        assert other.get(f"/api/vision/images/{image_id}").status_code == 404
        assert other.post("/api/vision/analyze", json={"image_id": image_id}).status_code == 404
        assert other.post("/api/agent/stream", json={"message": "继续核对", "conversation_id": conversation_id}).status_code == 404
        assert other.post("/api/agent/stream", json={"message": "核对照片", "image_id": image_id}).status_code == 404
    finally:
        other.close()


def test_keeps_photo_local_without_separate_consent(client, monkeypatch):
    monkeypatch.setattr(vision_service, "settings", replace(vision_service.settings, vision_api_key="test-provider"))
    calls = []

    def provider(self, image):
        calls.append(image.size)
        return {"observations": ["房源示例用于测试"]}

    monkeypatch.setattr(vision_service.VisionService, "_remote_analyze", provider)
    local = client.post("/api/vision/upload", files={"file": _image()}).json()["image_id"]
    remote = client.post("/api/vision/upload", files={"file": _image()}, data={"remote_consent": "true"}).json()["image_id"]
    assert client.post("/api/vision/analyze", json={"image_id": local}).json()["mode"] == "local-vision"
    assert not calls
    assert client.post("/api/vision/analyze", json={"image_id": remote}).json()["mode"] == "remote-vision"
    assert client.post("/api/vision/analyze", json={"image_id": remote}).json()["mode"] == "remote-vision"
    assert calls == [(64, 64)]


def test_sensitive_writes_reject_unrecognized_browser_origin(client):
    response = client.post("/api/reports", json={"kind": "valuation"}, headers={"Origin": "https://untrusted.example"})
    assert response.status_code == 403


def test_mcp_photo_grant_is_scoped_single_use_and_expires(client):
    import pytest
    from backend.app.agent.tools import execute_tool
    from backend.app.core.database import ImageGrant, SessionLocal
    from backend.mcp_server import analyze_house_image

    image_id = client.post("/api/vision/upload", files={"file": _image()}).json()["image_id"]
    path = "/api/vision/mcp-grant"
    body = {"image_id": image_id}
    assert client.post(path, json=body).status_code == 404
    client.post("/api/vision/analyze", json=body).raise_for_status()
    with TestClient(app) as other:
        assert other.post(path, json=body).status_code == 404
    with pytest.raises(ValueError):
        execute_tool("analyze_house_image", body)
    def grant():
        reply = client.post(path, json=body)
        assert "no-store" in reply.headers["cache-control"]
        return reply.json()["authorization_code"]

    old, current = grant(), grant()
    for key, code in [(image_id, old), ("elsewhere", current), (image_id, "")]:
        with pytest.raises(ValueError):
            analyze_house_image(key, code)
    assert analyze_house_image(image_id, current)["image_id"] == image_id
    with pytest.raises(ValueError):
        analyze_house_image(image_id, current)
    stale = grant()
    with SessionLocal() as db:
        row = db.get(ImageGrant, image_id)
        assert row.digest != stale
        row.expires_at = 1
        db.commit()
    with pytest.raises(ValueError):
        analyze_house_image(image_id, stale)
