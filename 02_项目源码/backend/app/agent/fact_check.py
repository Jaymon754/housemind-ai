"""Check the rendered Beijing fact lines against trusted tool values before publishing."""
from __future__ import annotations
import re

from .beijing import SALE, RENT, COMPARE


def check(report: str, evidence: dict) -> list[str]:
    """Reject a missing, duplicated or changed claim in a supported template."""
    issues = []

    def require(label: str, prefix: str, expected: str):
        matches = [line for line in lines if line.startswith(prefix)]
        if len(matches) != 1 or not matches[0].startswith(expected):
            issues.append(label)

    def section(title):
        parts = re.split(r"(?m)^### ", report)
        found = [s.splitlines()[1:] for s in parts[1:] if s.startswith(title + " [")]
        return found[0] if len(found) == 1 else []

    if SALE in evidence:
        lines = section("历史成交估值")
        e = evidence[SALE]["estimate"]
        require("成交点估计或区间", "历史成交点估计",
                f"历史成交点估计 **{e['value_cny']/10000:,.1f} 万元**，{e['nominal_pct']}% 参考区间 "
                f"**{e['low_cny']/10000:,.1f}–{e['high_cny']/10000:,.1f} 万元**。")
    if RENT in evidence:
        lines = section("租金参照")
        r = evidence[RENT]
        rent_lines = [s for s in lines if "元/㎡·月" in s]
        if len(rent_lines) != 1 or not rent_lines[0].startswith(r["period"] + " "):
            issues.append("租金月份")
        if len(rent_lines) != 1 or not rent_lines[0].partition(" ")[2].startswith(r["scope"] + "为 "):
            issues.append("租金样本口径")
        unit = f"**{r['unit_cny_sqm_month']:.2f} 元/㎡·月**"
        scaled = f"换算为 **{r['area_scaled_cny_month']:,.2f} 元/月**。"
        if len(rent_lines) != 1 or unit not in rent_lines[0] or scaled not in rent_lines[0]:
            issues.append("挂牌月租换算")
        if r.get("gross_yield_pct") is not None:
            basis = "自填月租" if r["scenario_basis"] == "user" else "城市样本面积换算月租"
            require("毛收益率及月租依据", "按", f"按{basis}和自填挂牌价计算，毛租金收益率为 **{r['gross_yield_pct']:.2f}%**。")
    if COMPARE in evidence:
        lines = section("双面积对照")
        pair = evidence[COMPARE]
        delta = round(pair["second"]["estimate"]["value_cny"] - pair["first"]["estimate"]["value_cny"], 2)
        expected = f"第二档比第一档的历史点估计变化 **{delta/10000:+,.2f} 万元**。"
        if sum(expected in line for line in lines) != 1:
            issues.append("两档估值差额")
    return issues
