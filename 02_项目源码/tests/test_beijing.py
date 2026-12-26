from __future__ import annotations

import json

import pytest

from ml.beijing import MODEL_PATH

PROPERTY = {
    "district": "朝阳",
    "business": "望京",
    "area_sqm": 90,
    "rooms": 2,
    "halls": 1,
    "floor_band": 2,
    "orientation": 1,
    "month": "2025-08",
    "asking_price_cny": 5_000_000,
}


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="prepare the real snapshot model with make beijing-data")
def test_beijing_model_and_rental_reference(client):
    meta = client.get("/api/beijing/meta").json()
    assert meta["available"]
    assert meta["metrics"]["rows_raw"] == 445_034
    assert meta["metrics"]["test_rows"] == 10_421
    response = client.post("/api/beijing/analyze", json=PROPERTY)
    assert response.status_code == 200, response.text
    result = response.json()
    estimate = result["estimate"]
    assert result["currency"] == "CNY"
    assert estimate["low_cny"] < estimate["value_cny"] < estimate["high_cny"]
    assert 0 < estimate["observed_coverage_pct"] < 100
    explanation = result["explanation"]
    total = explanation["base_cny"] + sum(row["amount_cny"] for row in explanation["contributions"])
    assert total == pytest.approx(estimate["value_cny"], abs=15)
    assert result["comparables"]
    assert all(row["count"] >= 5 and "source_code" not in row for row in result["comparables"])
    assert result["comparables_period"]["end"] == "2025-06"
    assert result["rental"]["area_scaled_cny_month"] == pytest.approx(7632.9)
    assert result["rental"]["gross_yield_pct"] == pytest.approx(1.83)
    assert result["rental"]["scenario_basis"] == "city_sample"

    july = client.post("/api/beijing/analyze", json={
        **PROPERTY, "month": "2025-07", "monthly_rent_cny": 0, "asking_price_cny": 4_000_000,
    }).json()
    assert july["estimate"] == estimate
    assert july["rental"]["unit_cny_sqm_month"] == 84.88
    assert july["rental"]["gross_yield_pct"] == 0
    assert july["rental"]["scenario_basis"] == "user"
    assert client.post("/api/beijing/analyze", json={**PROPERTY, "district": "西城"}).status_code == 422


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="prepare the real snapshot model with make beijing-data")
def test_beijing_calibration_follows_the_available_location(client):
    metrics = client.get("/api/beijing/meta").json()["metrics"]
    if "by_location" not in metrics:
        pytest.skip("legacy model, run make beijing-data for location calibration")
    names = client.get("/api/beijing/communities", params={"district": "朝阳", "business": "望京"}).json()["items"]
    for scope, fields in [("district", {"business": None}), ("business", {}), ("community", {"community": names[0]})]:
        result = client.post("/api/beijing/analyze", json={**PROPERTY, **fields}).json()
        estimate, reliability = result["estimate"], result["reliability"]
        stats = metrics["by_location"][scope]
        assert reliability["location_scope"] == scope
        assert estimate["observed_coverage_pct"] == stats["coverage_pct"]
        assert estimate["high_cny"] - estimate["low_cny"] == pytest.approx(stats["median_width_cny"], abs=2)
        assert stats["rows"] == metrics["test_rows"]
        slices = stats.get("slices", metrics["slices"])
        assert reliability["district_slice"] == slices["district"]["朝阳"]
        if scope != "community":
            assert stats["coverage_pct"] > stats["uncalibrated_coverage_pct"]


def _events(response):
    event_name = ""
    for line in response.iter_lines():
        if line.startswith("event: "):
            event_name = line[7:]
        elif line.startswith("data: "):
            yield event_name, json.loads(line[6:])


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="requires snapshot model")
def test_area_comparison_preserves_original_and_cites_both_models(client):
    message = "只改面积，比较 90㎡ 和 100㎡ 的历史估值、区间和可比成交，说明差额与依据。保留原房源。"
    with client.stream("POST", "/api/agent/stream", json={"message": message, "beijing": PROPERTY}) as response:
        events = list(_events(response))
    results = [item for event, item in events if event == "tool_result"]
    assert [item["name"] for item in results] == ["compare_beijing_areas", "search_property_knowledge"]
    pair = results[0]["data"]
    for name, area in [("first", 90), ("second", 100)]:
        model = client.post("/api/beijing/analyze", json={**PROPERTY, "area_sqm": area}).json()
        for key in ("estimate", "comparables", "explanation"):
            assert pair[name][key] == model[key]
    assert pair["delta_cny"] == pytest.approx(pair["second"]["estimate"]["value_cny"] - pair["first"]["estimate"]["value_cny"])
    conversation = next(item["conversation_id"] for event, item in events if event == "done")
    reply = client.get(f"/api/agent/conversations/{conversation}").json()["messages"][-1]
    assert "双面积对照" in reply["content"] and "TreeSHAP" in reply["content"]
    assert "只计一次" in reply["content"]
    citations = next(items for event, items in events if event == "citations")
    assert citations[0]["source_url"] == pair["first"]["source"]["url"]
    assert len(citations) >= 2 and citations[1]["category"] == "北京历史市场"
    with client.stream("POST", "/api/agent/stream", json={
        "conversation_id": conversation, "message": "再帮我核对这套的历史估值",
    }) as response:
        result = next(item["data"] for event, item in _events(response) if event == "tool_result")
    assert result["input"]["area_sqm"] == 90


@pytest.mark.skipif(not MODEL_PATH.is_file(), reason="prepare the real snapshot model with make beijing-data")
def test_beijing_agent_preserves_scope_and_evidence(client):
    with client.stream("POST", "/api/agent/stream", json={
        "message": "核对这套房的北京历史成交、归因及同期挂牌租金。",
        "beijing": PROPERTY,
    }) as response:
        assert response.status_code == 200
        events = list(_events(response))
    calls = [item["name"] for event, item in events if event == "tool_result"]
    assert calls == ["analyze_beijing_sale", "reference_beijing_rent", "search_property_knowledge"]
    citations = next(item for event, item in events if event == "citations")
    assert all(item["category"] == "北京历史市场" for item in citations)
    assert any("743957363" in item["source_url"] for item in citations)
    assert any("107471" in item["source_url"] for item in citations)
    done = next(item for event, item in events if event == "done")
    assert done["mode"] == "beijing-local"
    conversation = done["conversation_id"]
    assistant = client.get(f"/api/agent/conversations/{conversation}").json()["messages"][-1]
    assert assistant["meta"]["tool_records"][0]["data"]["explanation"]["contributions"]

    with client.stream("POST", "/api/agent/stream", json={
        "conversation_id": conversation, "message": "按 2025 年 7 月回看，把月租改为 8000 元",
    }) as response:
        followup = list(_events(response))
    rental = next(item["data"] for event, item in followup
                  if event == "tool_result" and item["name"] == "reference_beijing_rent")
    assert rental["period"] == "2025-07"
    assert rental["scenario_rent_cny_month"] == 8000
    assert rental["scenario_basis"] == "user"


def test_beijing_refuses_out_of_scope_dates(client):
    assert client.post("/api/beijing/analyze", json={**PROPERTY, "month": "2026-11"}).status_code == 422
    with client.stream("POST", "/api/agent/stream", json={
        "message": "北京朝阳 90㎡ 2室，2026年11月值多少钱？",
    }) as response:
        assert response.status_code == 200
        events = list(_events(response))
    assert [item["name"] for event, item in events if event == "tool_call"] == ["search_property_knowledge"]
    assert next(item for event, item in events if event == "done")["mode"] == "beijing-local"


def test_beijing_knowledge_scope_keeps_unsupported_questions_out(client):
    weather = client.post("/api/knowledge/search", json={"question": "明天北京会下雨吗？"}).json()
    assert weather["results"] == []
    related = client.post("/api/knowledge/search", json={
        "question": "北京历史成交区间与挂牌租金各是什么口径？", "category": "beijing",
    }).json()
    assert len({item["doc_id"] for item in related["results"]}) == 2
    assert all(item["category"] == "beijing" for item in related["results"])
