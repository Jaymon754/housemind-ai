from backend.app.agent import beijing
from backend.app.agent.ledger import build_ledger
from backend.app.agent.tools import execute_tool
from scripts.check_review_release import CASE


def checklist(intent, name, data, message="", **context):
    turn = beijing.Turn({**CASE, **context}, None, intent)
    report = build_ledger(message, turn, [{"name": name, "label": "工具", "data": data}], [])
    return {item["id"]: item for item in report["items"]}


def test_ledger_tool_name_does_not_prove_the_evidence_exists():
    items = checklist("sale", beijing.SALE, {}, "核对可比、归因和来源")
    assert set(items) == {"valuation", "comparables", "attribution", "source"}
    assert all(item["status"] == "missing" and not item["evidence"] for item in items.values())
    assert checklist("photo", beijing.PHOTO, {})["photo"]["status"] == "missing"
    data = {"estimate": {"value_cny": 5000000, "low_cny": 3800000, "high_cny": 6100000},
            "comparables": [{"count": 4}]}
    items = checklist("sale", beijing.SALE, data)
    assert items["valuation"]["status"] == "covered" and items["comparables"]["status"] == "missing"


def test_ledger_requires_price_month_and_recomputed_yield():
    rent = execute_tool(beijing.RENT, CASE)["data"]
    assert checklist("rent", beijing.RENT, rent)["yield"]["status"] == "covered"
    no_price = checklist("rent", beijing.RENT, rent, "算毛收益率", asking_price_cny=None)
    assert no_price["rent"]["status"] == "covered" and no_price["yield"]["status"] == "needs_input"
    for change in [{"gross_yield_pct": None}, {"gross_yield_pct": 12}, {"period": "2025-07"}]:
        assert checklist("rent", beijing.RENT, {**rent, **change})["yield"]["status"] == "missing"


def test_comparison_counts_shared_groups_only_when_observed():
    pair = execute_tool(beijing.COMPARE, {**CASE, "other_area_sqm": 100})["data"]
    def inspect():
        return checklist("compare", beijing.COMPARE, pair, other_area_sqm=100)

    assert inspect()["compare"]["status"] == "covered"
    assert "只计一次" in inspect()["shared-sample"]["detail"]
    pair["second"]["comparables"][0] = {**pair["second"]["comparables"][0], "area_band": 999}
    assert "首组不同" in inspect()["shared-sample"]["detail"]
    pair["first"]["comparables"] = []
    assert inspect()["shared-sample"]["status"] == "missing"
    pair["delta_cny"] += 1
    assert inspect()["compare"]["status"] == "missing"
