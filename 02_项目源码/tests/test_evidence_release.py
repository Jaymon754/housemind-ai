from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from backend.app.core.database import ImageDeletion, ImageGrant, SessionLocal
from backend.app.core.ownership import consume_image_grant
from backend.app.services.vision_service import get_vision_service
from backend.main import app
from ml.evaluate_evidence import evaluate, score
from scripts.summarize_pilot import summarize


def test_evidence_benchmark_does_not_credit_missing_or_wrong_source():
    sources = [{"section": "甲", "content": "结论"}, {"section": "乙", "content": "条件"}]
    assert score("结论 [1]", sources, "甲", "结论")["linked"]
    for answer in ("结论 [2]", "结论\n另一条 [1]", "结论 [0]", "结论 [4]"):
        assert not score(answer, sources, "甲", "结论")["linked"]
    assert not score("条件 [1]", sources, "甲", "条件")["linked"]


def test_short_sections_keep_exception_and_formula():
    from ml import evaluate_evidence
    raw = Path(evaluate_evidence.__file__).with_name("evidence_cases.json").read_bytes()
    results = evaluate(raw)["summary"]
    assert results["with"]["linked"] == results["supported"] == 20
    assert results["with"]["abstained"] == results["unrelated"] == 6
    assert results["without"]["matched"] == 0


def test_voluntary_records_are_recomputed_and_deduplicated():
    row = {"schema": "wangjing-v1", "id": "e"*24, "prior": False, "readMs": 100,
           "willingness": "未回答", "reuse": "未回答",
           "before": {"choices": ["是", "否", "是", "不确定"], "wrong": 3, "unsure": 1, "correct": 0, "elapsedMs": 4200},
           "after": {"choices": ["否", "是", "否", "是"], "wrong": 0, "unsure": 0, "correct": 4, "elapsedMs": 2100}}
    result = summarize([row, row])
    assert result["重复导出"] == 1 and result["记录数"] == 1
    assert result["前测"]["误判率%"] == 75 and result["后测"]["误判率%"] == 0
    with pytest.raises(ValueError):
        summarize([row, {**row, "reuse": "愿意"}])
    bad = deepcopy(row)
    bad["before"]["correct"] = 3
    with pytest.raises(ValueError):
        summarize([bad])


def test_image_deletion_revokes_grants_and_issues_receipt(client):
    image = BytesIO()
    Image.new("RGB", (80, 60)).save(image, "JPEG")
    image_id = client.post("/api/vision/upload", files={"file": ("room.jpg", image.getvalue(), "image/jpeg")}).json()["image_id"]
    body = {"image_id": image_id}
    client.post("/api/vision/analyze", json=body).raise_for_status()
    def grant():
        return client.post("/api/vision/mcp-grant", json=body).json()["authorization_code"]

    code = grant()
    def redeem(_):
        try:
            consume_image_grant(image_id, code)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(max_workers=3) as workers:
        assert sum(workers.map(redeem, range(3))) == 1
    path = "/api/vision/images/" + image_id
    code = grant()
    with TestClient(app) as other:
        assert other.delete(path).status_code == 404
    assert client.get(path).status_code == 200
    receipt = client.delete(path).json()["receipt"]
    with SessionLocal() as db:
        assert db.get(ImageDeletion, receipt) is not None
        assert db.get(ImageGrant, image_id) is None
    assert not any(get_vision_service().upload_dir.glob(image_id + "*"))
    assert client.get(path).status_code == 404
    with pytest.raises(ValueError):
        consume_image_grant(image_id, code)
