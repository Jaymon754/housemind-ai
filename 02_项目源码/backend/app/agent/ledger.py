"""Turn-level evidence ledger for the Beijing verification workflow.

The ledger is deliberately mechanical: it only turns explicit asks into visible
obligations and records which tool/citation satisfied each one.  It is not a
second opinion model and never changes the tools, numbers or citations.
"""
from __future__ import annotations

from math import isfinite
import re
from typing import Any

from .beijing import COMPARE, KNOWLEDGE, PHOTO, RENT, SALE

_SOURCE_ASK = re.compile(r"来源|原文|引用|口径|依据|规则|为什么|区别|怎么算|定义|含义")
_WHY_ASK = re.compile(r"为什么|归因|SHAP|shap|贡献|解释")
_COMPARABLE_ASK = re.compile(r"可比|成交组|成交样本|样本|同小区|小区")
_RETURN_ASK = re.compile(r"收益率|回报|年化|租金回报")


def _item(key: str, label: str, status: str, detail: str, evidence: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": key,
        "label": label,
        "status": status,
        "detail": detail,
        "evidence": evidence or [],
    }


def _number(value: Any) -> bool:
    return type(value) in (int, float) and isfinite(value)


def _has_estimate(data: dict) -> bool:
    estimate = data.get("estimate") or {}
    low, price, high = (estimate.get(k) for k in ("low_cny", "value_cny", "high_cny"))
    return all(_number(v) for v in (low, price, high)) and low <= price <= high and price > 0


def _first_group(data: dict) -> dict | None:
    # Match the first group actually shown by report_for, not another geographic level.
    rows = data.get("comparables") or []
    if rows and type(rows[0].get("count")) is int and rows[0]["count"] >= 5:
        return rows[0]
    return None


def build_ledger(
    message: str,
    turn: Any,
    records: list[dict[str, Any]],
    citations: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return a compact checklist of the evidence the user explicitly asked for.

    ``turn`` is the validated Beijing turn.  Records and citations come from the
    already executed tools/report; this function does not call a model.
    """
    if turn is None:
        return None
    data = {r["name"]: r.get("data") or {} for r in records}
    labels = {r["name"]: r.get("label", r["name"]) for r in records}
    items: list[dict[str, Any]] = []

    def check(key: str, label: str, tool: str, ok: bool, success: str, missing: str) -> None:
        items.append(_item(key, label, "covered" if ok else "missing", success if ok else missing,
                           [labels[tool]] if ok and tool in labels else []))

    if turn.intent == "blocked":
        items.append(_item("scope", "时间与市场范围", "blocked", turn.notice or "当前问题超出现有数据范围。"))
    elif turn.intent == "clarify":
        items.append(_item("input", "继续核验所需信息", "needs_input", turn.notice or "需要补充房源参数或照片。"))

    if turn.intent in {"sale", "overview"}:
        sale = data.get(SALE, {})
        check("valuation", "历史估值与参考区间", SALE, _has_estimate(sale),
              "成交工具返回历史点估计和区间。", "尚缺完整的点估计与区间。")
        group = _first_group(sale)
        if _COMPARABLE_ASK.search(message) or (sale and not group):
            check("comparables", "可比成交组与最低样本量", SALE, bool(group),
                  f"首组有 {group['count']} 笔可比成交。" if group else "",
                  "未取得达到 5 笔门槛的可比组，无法核对分组中位数。")
        if _WHY_ASK.search(message):
            explanation = sale.get("explanation") or {}
            parts = explanation.get("contributions") or []
            complete = (_number(explanation.get("base_cny")) and bool(parts)
                        and all(_number(c.get("amount_cny")) for c in parts))
            check("attribution", "特征贡献与模型解释", SALE, complete,
                  "已取得 TreeSHAP 基准和特征贡献，可逐项核对。", "尚缺基准或归因结果。")

    if turn.intent in {"rent", "overview"}:
        rent = data.get(RENT, {})
        same_period = rent.get("period") == turn.context.get("month") and bool(rent.get("period"))
        check("rent", "同期租金参照", RENT, same_period and _number(rent.get("area_scaled_cny_month")),
              "已取得选定月份全市挂牌样本换算的月租。", "尚缺同月挂牌样本换算结果。")
        asking = turn.context.get("asking_price_cny")
        if _RETURN_ASK.search(message) or (turn.intent == "rent" and asking):
            if not asking:
                items.append(_item("yield", "毛租金收益率", "needs_input", "请先补充挂牌总价，才能计算毛收益率。"))
            else:
                monthly, gross = rent.get("scenario_rent_cny_month"), rent.get("gross_yield_pct")
                verified = (same_period and _number(monthly) and _number(gross)
                            and gross == round(monthly * 1200 / asking, 2))
                check("yield", "收益率计算与用户假设", RENT, verified,
                      "已按月租和挂牌价核对毛收益率，尚未扣除费用。", "缺少可核对的同月收益率计算。")

    if turn.intent == "compare":
        pair = data.get(COMPARE, {})
        first, second = pair.get("first") or {}, pair.get("second") or {}
        valid = (_has_estimate(first) and _has_estimate(second)
                 and first.get("input", {}).get("area_sqm") == turn.context["area_sqm"]
                 and second.get("input", {}).get("area_sqm") == turn.context["other_area_sqm"]
                 and pair.get("delta_cny") == round(second["estimate"]["value_cny"] - first["estimate"]["value_cny"], 2))
        check("compare", "两档面积、差额与参考区间", COMPARE, valid,
              "已核对两档面积、历史估计差额和区间。", "尚缺完整、可互相核对的双面积结果。")
        a, b = _first_group(first), _first_group(second)
        detail = (f"两档共用同一组 {a['count']} 笔成交，只计一次。" if a and a == b
                  else "两档展示的首组不同，不能据此推断样本完全独立。")
        check("shared-sample", "两档成交样本查重", COMPARE, bool(a and b),
              detail, "至少一档缺少达到门槛的可比组，无法判断是否共用样本。")

    if turn.intent == "knowledge" or (turn.intent in {"sale", "overview", "rent"} and _SOURCE_ASK.search(message)):
        sources = [c["title"] for c in citations if c.get("title") and c.get("section") and c.get("index")]
        if turn.intent == "knowledge" and not data.get(KNOWLEDGE, {}).get("results"):
            sources = []
        items.append(_item("source", "可定位引用", "covered" if sources else "missing",
                           f"报告含 {len(sources)} 条可定位引用。" if sources else "尚未取得可定位引用。",
                           sources[:3]))

    if turn.intent == "photo" or PHOTO in data:
        photo = data.get(PHOTO, {})
        observed = any((photo.get(key) or {}).get("observations") for key in ("semantic", "features"))
        check("photo", "照片可见线索与现场问题", PHOTO, observed,
              "照片只提供可见线索和核验清单，不改估值。", "尚缺照片观察结果。")

    if not items:
        return None
    returned = sum(item["status"] == "covered" for item in items)
    if turn.intent == "blocked":
        verdict = "blocked"
    elif turn.intent == "clarify":
        verdict = "needs_input"
    elif returned == len(items):
        verdict = "covered"
    else:
        verdict = "partial"
    return {"items": items, "covered": returned, "total": len(items), "verdict": verdict}
