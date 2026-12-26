from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from xgboost import XGBRegressor

from backend.app.schemas.requests import BeijingValuationRequest
from backend.app.services.beijing_service import BeijingModelUnavailable, BeijingService
from ml.beijing import (
    ABSOLUTE_INTERVAL_METHOD, FEATURES, PRICE_BANDS, RELATIVE_INTERVAL_METHOD, feature_matrix, price_interval,
)
from ml.train_beijing import calibrate_intervals, comparable_baseline, comparable_groups


@pytest.fixture(scope="module")
def model():
    values = np.array([
        [area, 2, 1, 1, 1, 50000, 51000, 53000] for area in range(50, 111)
    ], dtype=np.float32)
    fitted = XGBRegressor(n_estimators=4, max_depth=2, n_jobs=1)
    fitted.fit(values, values[:, 0] * 50000)
    return fitted


def legacy_artifact(model):
    thin_slice = {"rows": 45, "mae_cny": 600000, "coverage_pct": 69.0, "median_width_cny": 1200000}
    return {
        "model": model,
        "geography": [{("朝阳",): (50000, 200)}, {("朝阳", "望京"): (51000, 100)},
                      {("朝阳", "望京", "示例小区"): (53000, 10)}],
        "city_baseline": 48000,
        "comparables": [],
        "interval_offsets": (-600000, 600000),
        "metrics": {"coverage_pct": 79.32, "slices": {"district": {"朝阳": thin_slice}}},
    }


@pytest.mark.parametrize("named", [True, False])
def test_beijing_prediction_accepts_legacy_named_and_unnamed_artifacts(model, named):
    booster = model.get_booster()
    booster.feature_names = list(FEATURES) if named else None
    service = BeijingService(legacy_artifact(model))
    result = service.analyze(BeijingValuationRequest(
        district="朝阳", business="望京", community="示例小区", area_sqm=90, rooms=2, month="2025-08",
    ))
    value = result["estimate"]["value_cny"]
    explanation = result["explanation"]
    assert {item["feature"] for item in explanation["contributions"]} == set(FEATURES)
    assert explanation["base_cny"] + sum(item["amount_cny"] for item in explanation["contributions"]) == pytest.approx(value, abs=3)
    assert result["estimate"]["low_cny"] < value < result["estimate"]["high_cny"]
    assert result["reliability"]["level"] == "caution"
    assert result["reliability"]["community_history_rows"] == 10
    assert any("69.0%" in warning for warning in result["reliability"]["warnings"])
    assert result["reliability"]["method"] == ABSOLUTE_INTERVAL_METHOD


def test_model_loader_rejects_a_conflicting_feature_order(model):
    booster = model.get_booster()
    booster.feature_names = list(FEATURES)
    with pytest.raises(BeijingModelUnavailable, match="特征顺序"):
        BeijingService({**legacy_artifact(model), "feature_names": list(reversed(FEATURES))})

    with pytest.raises(ValueError, match="特征顺序"):
        feature_matrix(pd.DataFrame([np.ones(len(FEATURES))], columns=list(reversed(FEATURES))))


def test_comparable_baseline_filters_test_rows_and_uses_city_fallback():
    recent = {
        "district": "朝阳", "business": "望京", "community": "北门", "rooms": 2,
        "sale_date": 20250601, "area_sqm": 91, "price": 4550000, "unit_price": 50000,
    }
    test = pd.DataFrame([
        {**recent, "sale_date": 20250701, "price": 9100000, "unit_price": 100000},
        {**recent, "sale_date": 20250701, "district": "丰台", "business": "大红门", "community": "南门"},
        {**recent, "sale_date": 20250701, "rooms": 6},
    ])
    groups = comparable_groups(pd.concat([pd.DataFrame([recent] * 5), test]))
    prices, counts = comparable_baseline(test, groups, np.array([1, 2, 3]))
    assert prices.tolist() == [4550000, 4550000, 3]
    assert counts["community"] == counts["city"] == counts["historical_district"] == 1
    assert all(group["count"] == 5 for group in groups)


def test_interval_calibration_respects_predicted_price_brackets_and_scale():
    points = np.repeat([2000000, 4000000, 7000000], 250)
    outcomes = points * np.tile(np.linspace(0.8, 1.2, 250), 3)
    absolute, relative = calibrate_intervals(outcomes, points)
    assert relative["method"] == RELATIVE_INTERVAL_METHOD
    assert relative["calibration_rows"] == dict.fromkeys(PRICE_BANDS, 250)
    quote = np.array([2000000, 7000000])
    low, high = price_interval(quote, relative)
    assert np.all((low < quote) & (quote < high))
    assert high[1] - low[1] > 3 * (high[0] - low[0])
    fixed_low, fixed_high = price_interval(np.array([2000000, 4000000, 7000000]), absolute)
    assert fixed_high - fixed_low == pytest.approx([fixed_high[0] - fixed_low[0]] * 3)
