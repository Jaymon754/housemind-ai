"""Run the actual browser inference module against the fitted XGBoost model."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.app.schemas.requests import BeijingValuationRequest
from backend.app.services.beijing_service import get_beijing_service
from ml.beijing import MODEL_PATH, feature_matrix, price_interval

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not MODEL_PATH.is_file(), reason="run make beijing-data first")
HOME = {"district": "朝阳", "business": "望京", "area_sqm": 90, "rooms": 2,
        "halls": 1, "floor_band": 2, "orientation": 1}


def test_profile_excludes_private_fields_and_rejects_invalid_inputs(client):
    route = "/api/beijing/area-profile"
    response = client.post(route, json={**HOME, "asking_price_cny": 5000000, "monthly_rent_cny": 8000})
    assert response.status_code == 200
    data = response.json()
    assert set(data) == {"base", "trees", "policy"}
    assert data == client.post(route, json=HOME).json()
    assert len(data["trees"]) == get_beijing_service().booster.num_boosted_rounds()
    assert client.post(route, json={**HOME, "district": "西城"}).status_code == 422
    assert client.post(route, json={**HOME, "area_sqm": 301}).status_code == 422


def test_typescript_matches_xgboost_in_three_location_scopes(client):
    node = shutil.which("node")
    if not node or int(subprocess.check_output([node, "-v"], text=True).strip()[1:].split(".")[0]) < 22:
        pytest.skip("Node.js 22.6+ required for TypeScript integration test")
    service = get_beijing_service()
    community = service.community_options("朝阳", "望京")[0]
    areas = [*range(20, 301), 20.01, 65.89, 89.99, 90.01, 111.67, 299.99]
    cases = []
    for scope, fields in (("district", {"business": None, "halls": None}),
                          ("business", {}), ("community", {"community": community})):
        home = {**HOME, **fields}
        profile = client.post("/api/beijing/area-profile", json=home).json()
        features = service._features(BeijingValuationRequest(**home))
        points = service.booster.predict(feature_matrix([[a, *features[1:]] for a in areas]))
        low, high = price_interval(points, service.location_policies.get(scope, service.interval_policy))
        expected = [[float(p), round(float(lo)), round(float(hi))] for p, lo, hi in zip(points, low, high)]
        cases.append({"profile": profile, "areas": areas, "expected": expected, "scope": scope})
    check = """
        import { readFileSync } from 'node:fs'
        import { deepStrictEqual } from 'node:assert'
        import { inferArea } from './frontend/src/lib/beijingArea.ts'
        for (const {profile, areas, expected, scope} of JSON.parse(readFileSync(0, 'utf8'))) {
          areas.forEach((area, i) => {
            const {value_cny, low_cny, high_cny} = inferArea(profile, area)
            deepStrictEqual([value_cny, low_cny, high_cny], expected[i], scope + ' ' + area)
          })
        }
    """
    subprocess.run([node, "--experimental-strip-types", "--input-type=module", "-e", check],
                   input=json.dumps(cases), check=True, text=True, cwd=ROOT)
