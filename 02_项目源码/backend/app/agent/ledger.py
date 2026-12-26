"""Turn-level evidence ledger for the Beijing verification workflow.

The ledger is deliberately mechanical: it only turns explicit asks into visible
obligations and records which tool/citation satisfied each one.  It is not a
second opinion model and never changes the tools, numbers or citations.
"""
from __future__ import annotations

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


def _presence(records: list[dict[str, Any]], names: set[str]) -> list[str]:
    return [record["label"] for record in records if record["name"] in names]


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
    names = {record["name"] for record in records}
    items: list[dict[str, Any]] = []

    def covered(key: str, label: str, ok: bool, detail: str, evidence: list[str] | None = None) -> None:
        items.append(_item(key, label, "covered" if ok else "missing", detail, evidence))

    if turn.intent == "blocked":
        items.append(_item("scope", "时间与市场范围", "blocked", turn.notice or "当前问题超出现有数据范围。"))
    elif turn.intent == "clarify":
        items.append(_item("input", "继续核验所需信息", "needs_input", turn.notice or "需要补充房源参数或照片。"))
    elif turn.intent in {"sale", "overview"}:
        covered("valuation", "历史估值、区间与可比样本", SALE in names or COMPARE in names,
                "成交工具返回点估计、80% 区间和分组可比。" if SALE in names else "尚缺估值工具结果。",
                _presence(records, {SALE, COMPARE}))
        if turn.intent == "overview":
            covered("rent", "同期租金参照与收益率口径", RENT in names,
                    "租赁工具按选定月份返回全市挂牌样本口径。" if RENT in names else "尚缺租赁工具结果。",
                    _presence(records, {RENT}))
        if _WHY_ASK.search(message):
            covered("attribution", "特征贡献与模型解释", bool(names & {SALE, COMPARE}),
                    "TreeSHAP 贡献已随成交工具返回，可逐项加总核对。" if names & {SALE, COMPARE} else "尚缺归因结果。",
                    _presence(records, {SALE, COMPARE}))
        if _COMPARABLE_ASK.search(message):
            covered("comparables", "可比成交组与最低样本量", SALE in names or COMPARE in names,
                    "可比组按位置、户型和面积段给出，并显示成交笔数。" if names & {SALE, COMPARE} else "尚缺可比组结果。",
                    _presence(records, {SALE, COMPARE}))
        if _SOURCE_ASK.search(message):
            covered("source", "可回到原文的引用", bool(citations),
                    f"报告含 {len(citations)} 条可定位引用。" if citations else "尚未取得引用。",
                    [citation["title"] for citation in citations[:3]])
    elif turn.intent == "rent":
        covered("rent", "同期租金参照", RENT in names,
                "租赁工具按选定月份返回全市挂牌样本口径。" if RENT in names else "尚缺租赁工具结果。",
                _presence(records, {RENT}))
        if _RETURN_ASK.search(message) or turn.context.get("asking_price_cny"):
            covered("yield", "收益率计算与用户假设", RENT in names,
                    "收益率以用户输入的挂牌价为分母，并列出未扣除项。" if RENT in names else "尚缺收益率计算。",
                    _presence(records, {RENT}))
        if _SOURCE_ASK.search(message):
            covered("source", "租金口径的原文依据", bool(citations),
                    f"报告含 {len(citations)} 条可定位引用。" if citations else "尚未取得引用。",
                    [citation["title"] for citation in citations[:3]])
    elif turn.intent == "compare":
        covered("compare", "两档面积、差额与参考区间", COMPARE in names,
                "对照工具保留原房源并返回两档结果。" if COMPARE in names else "尚缺双面积工具结果。",
                _presence(records, {COMPARE}))
        covered("shared-sample", "共用成交组只计一次", COMPARE in names,
                "报告标明两档共用的可比组成交笔数。" if COMPARE in names else "尚缺共用样本核查。",
                _presence(records, {COMPARE}))
    elif turn.intent == "knowledge":
        covered("source", "知识库原文与引用", KNOWLEDGE in names and bool(citations),
                f"知识工具返回 {len(citations)} 条可定位引用。" if citations else "尚未取得可定位引用。",
                [citation["title"] for citation in citations[:3]])
    elif turn.intent == "photo":
        covered("photo", "照片可见线索与现场问题", PHOTO in names,
                "照片工具只输出可见线索与现场核验清单，不改估值。" if PHOTO in names else "尚缺照片分析结果。",
                _presence(records, {PHOTO}))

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
