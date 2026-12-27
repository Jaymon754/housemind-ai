"""Plan and synthesize the scoped Beijing evidence workflow."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ValidationError

from ml.beijing import RENT_REFERENCES

from ..core.provider import complete
from ..core.config import settings
from ..schemas.requests import BeijingValuationRequest
from ..services.beijing_service import BeijingModelUnavailable, get_beijing_service

DISTRICT_NAMES = ("东城", "西城", "朝阳", "海淀", "丰台", "石景山", "通州", "昌平", "大兴",
                  "顺义", "房山", "门头沟", "平谷", "密云", "怀柔", "延庆")

SALE = "analyze_beijing_sale"
COMPARE = "compare_beijing_areas"
RENT = "reference_beijing_rent"
KNOWLEDGE = "search_property_knowledge"
PHOTO = "analyze_house_image"
CURRENT = "这个请求涉及当前市场。北京估值与租赁只覆盖 2025 年 7–8 月历史回看，无法给出现在的估价或签约租金。"
OUT_OF_PERIOD = "北京历史回看只支持 2025 年 7 月和 8 月。请明确选择其中一个月份。"
OTHER_MARKET = "目前的历史估值覆盖北京和美国金县两个市场。请确认城市，或提供北京历史案例的参数。"
NEED_PROPERTY = "请补充行政区、建筑面积（㎡）和卧室数，或者从北京估值页带入一套房源。"
NEED_PHOTO = "请在当前消息附上一张你有权使用的房源照片，我会整理可见线索和现场核验事项。"
_PROPERTY_WORDS = re.compile(r"房|价|估值|租|成交|挂牌|学区|物业")
_OTHER_CN_MARKETS = re.compile(
    r"上海|深圳|广州|杭州|成都|重庆|南京|天津|武汉|苏州|西安|厦门|青岛|宁波|长沙|郑州|济南|合肥|佛山|"
    r"东莞|中山|珠海|惠州|昆明|贵阳|南宁|南昌|福州|太原|沈阳|大连|海口|兰州|银川|乌鲁木齐|哈尔滨|长春|香港|澳门|台湾|"
    r"河北|河南|山东|江苏|浙江|福建|江西|广东|广西|海南|四川|贵州|云南|湖南|湖北|陕西|山西|甘肃|青海|"
    r"内蒙古|黑龙江|辽宁|吉林|安徽|西藏|新疆|宁夏"
)
_KING_COUNTY = re.compile(r"金县|King\s+County|西雅图|Seattle|美元|美金|USD", re.I)
_US_CASE = re.compile(r"\b98\d{3}\b|\$\s*\d|平方英尺|\bsqft\b", re.I)
_CURRENT_PRICE = re.compile(
    r"(?:现在|当前|目前|今日|今天|如今|实时|最新|当下|本月|今年|现行|近期)\s*(?:的?\s*)"
    r"(?:房价|估价|估值|市价|租金|实际租金|市场(?:价|租金)|成交(?:价|记录)?|挂牌(?:价)?|值(?:多少|多少钱)|能租|"
    r"能卖|可以买|出租|买入|开价|价格|还有多少钱)|"
    r"(?:房价|租金|市价|挂牌价|成交价|报价|今天|现在|目前|当前)\s*(?:到|在|是|值|有|大概)?\s*(?:多少钱|多少元|多少万)|"
    r"现价|\b(?:current|live|today['’]s|latest)\s+(?:market|price|rent|valuation)\b|"
    r"(?:现在|今天|当前|目前|本月|今年).{0,16}(?:值多少|多少钱|卖多少|能卖|租多少|能租|估个价)",
    re.I,
)
_SALE_TERMS = re.compile(r"估值|成交|可比|报价|挂牌价|房价|价格|归因|shap|区间|值多少|总价|买入", re.I)
_RENT_TERMS = re.compile(r"月租|租金|租赁|租售|出租|收益率|回报|年化|投资测算|rent|yield", re.I)
_PHOTO_TERMS = re.compile(r"照[片相]|图[片像]|看图|这张图|装修线索|\bphoto\b", re.I)
_KNOWLEDGE_TERMS = re.compile(
    r"是什么|什么意思|什么叫|为何|为什么|怎么理解|怎么算|如何|区别|等于|定义|口径|公式|代表|介绍|解释|"
    r"样本|记录|网签|残差|校准|训练|检验|因果|哪几|哪些|分母|分子|计入|包含|能否|是否|能不能|"
    r"当作|还是|来自|来源|证据|出处|依据|引用|签约|合同|中位数|覆盖率|算不算"
)
_ACTIVE_TERMS = re.compile(r"帮我算|帮我查|测算|核对(?:这套|房源|这个|北京)|回看|计算一下|算一下|重新估|重算|收益会怎样")
_SOURCE_TERMS = re.compile(r"来源|证据|出处|口径|引用|依据")
_CASE_TERMS = re.compile(r"这套|这间|这户|这处|该房|我的房|这栋|这个案例|该案例|刚才的房|本房源")
_EDIT_TERMS = re.compile(r"改为|改成|改到|换成|换到|设为|调整[到为]|变成|变为|调到|改一下")
_BUSINESS_EDIT = re.compile(r"商圈\s*(?:" + _EDIT_TERMS.pattern + r"|:)")
_PRESENT_TERMS = re.compile(r"现在|当前|目前|今日|今天|如今|实时|最新|当下|本月|今年|现行|近期|现价|此刻|today|current|live|latest", re.I)
_AMOUNT = r"\s*(?:调整[到为]|改成|改为|改到|换成|设为|按|算作|为|是|:)?\s*(?!20\d{2}\s*[-年/])([+-]?\d+(?:\.\d+)?)\s*(万)?\s*元?"
_RENT_AMOUNT = re.compile(r"(?:月租金?|每月租金|租金)" + _AMOUNT)
_ASKING_AMOUNT = re.compile(r"(?:挂牌(?:总)?价|报价|总价)" + _AMOUNT)
_AREA = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(?:平方米|平米|平(?!方英尺)|m2)", re.I)
_COMPARE_TERMS = re.compile(r"对比|比较|相差|差额|差多少|差价|对照|哪[个种]|vs", re.I)
_ROOMS = re.compile(r"([+-]?\d+|[一二两三四五六七八九十])\s*(?:居|室)")
_HALLS = re.compile(r"([+-]?\d+|[零一二两三四五六七八])\s*厅")
_CN_NUMBERS = {word: index for index, word in enumerate("零一二三四五六七八九十")}
_CN_NUMBERS.update({"两": 2, "十一": 11, "十二": 12})


def _number(value: str) -> int:
    return _CN_NUMBERS[value] if value in _CN_NUMBERS else int(value)


def _periods(text: str) -> set[str]:
    dates = re.findall(r"(?<!\d)(20\d{2})\s*[-年/.]\s*(\d{1,2})(?!\d)\s*月?", text)
    periods = {f"{year}-{int(month):02d}" for year, month in dates}
    for month in re.findall(r"(?<!\d)(\d{1,2}|十一|十二|[一二三四五六七八九十])\s*月", text):
        periods.add(f"2025-{_number(month):02d}")
    return periods


def _amount(match: re.Match) -> float:
    return float(match[1]) * (10_000 if match[2] else 1)


def _describe_changes(before: dict, after: dict) -> str | None:
    fields = {
        "district": ("行政区", "区"), "area_sqm": ("面积", "㎡"), "rooms": ("卧室", " 室"),
        "halls": ("厅数", " 厅"), "month": ("租金月份", ""),
        "asking_price_cny": ("挂牌价", " 元"), "monthly_rent_cny": ("月租", " 元"),
    }

    def show(value, unit):
        if value is None:
            return "按全市样本换算" if unit == " 元" else "未知"
        if isinstance(value, (float, int)):
            return f"{value:,.2f}".rstrip("0").rstrip(".") + unit
        return value + unit

    changes = [
        f"{label}从{show(before[key], unit)}改为{show(after[key], unit)}"
        for key, (label, unit) in fields.items() if before.get(key) is not None and after[key] != before[key]
    ]
    if before.get("business") and not after["business"]:
        changes.append("已清除原商圈与小区")
    return "本轮" + "，".join(changes) + "。" if changes else None


@dataclass(frozen=True)
class Turn:
    """Server-owned context and planned scope for one turn."""

    context: dict
    remembered: dict | None
    intent: Literal["sale", "compare", "rent", "knowledge", "overview", "explore", "photo", "clarify", "blocked"]
    notice: str | None = None
    kb_allowed: bool = True


def is_king_county_case(text: str) -> bool:
    return bool(_KING_COUNTY.search(text) or _US_CASE.search(text))


def resolve_turn(
    message: str, supplied: BeijingValuationRequest | None, previous: dict | None,
    force_beijing: bool = False, image_id: str | None = None, king_county_history: bool = False,
) -> Turn | None:
    normalized = unicodedata.normalize("NFKC", message.replace("㎡", "平米"))
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", normalized)
    is_beijing = bool(re.search(r"北京(?!时间)|\bbeijing\b", text, re.I))
    local_scope = supplied is not None or previous is not None or is_beijing or force_beijing
    remembered = previous or (supplied.model_dump() if supplied else {})
    other_market = _OTHER_CN_MARKETS.search(text) and (_PROPERTY_WORDS.search(text) or local_scope)
    if other_market or (local_scope and _KING_COUNTY.search(text)):
        return Turn({}, remembered if local_scope else None, "blocked", OTHER_MARKET, kb_allowed=False)
    if not local_scope and not is_king_county_case(text):
        cny = re.search(r"人民币|\bCNY\b|\d+(?:\.\d+)?\s*(?:万元|元)", text, re.I)
        financial_request = (_SALE_TERMS.search(text) or _RENT_TERMS.search(text)) and not _KNOWLEDGE_TERMS.search(text)
        if (cny and _PROPERTY_WORDS.search(text)) or (financial_request and not king_county_history):
            return Turn({}, None, "clarify", OTHER_MARKET, kb_allowed=False)
    if not local_scope:
        return None

    # Date/market constraints must be evaluated even when the UI attached a case.
    months = _periods(text)
    years = set(re.findall(r"(?<!\d)(20\d{2})\s*年(?!\s*(?:建|改造|装修|竣工))", text))
    if months - RENT_REFERENCES.keys() or years - {"2025"} or len(months) > 1:
        return Turn({}, remembered, "blocked", OUT_OF_PERIOD)
    conceptual = bool(_KNOWLEDGE_TERMS.search(text) and re.search(r"区别|等于|口径|什么叫|代表|当作", text)
                      and not _ACTIVE_TERMS.search(text))
    current = _PRESENT_TERMS.search(text)
    if not conceptual and ((_CURRENT_PRICE.search(text) and (not months or current))
                           or (current and (_SALE_TERMS.search(text) or _RENT_TERMS.search(text)))):
        return Turn({}, remembered, "blocked", CURRENT)

    # Bind an explicit reply to the verified district before looking for district
    # names in the text. A business name can itself contain a district name.
    edit = _BUSINESS_EDIT.search(text)
    if edit:
        case = supplied.model_dump() if supplied is not None else dict(remembered)
        if not case:
            return Turn({}, remembered, "clarify", NEED_PROPERTY, kb_allowed=False)
        prefix = text[:edit.start()].strip()
        name = text[edit.end():].strip().rstrip("。.!").strip()
        if prefix not in {"", "把", "将", "请把", "请将", "帮我把"} or not name:
            return Turn({}, remembered, "clarify", "请单独发送“商圈改为”加商圈名称，换区请另发一条消息。", kb_allowed=False)
        try:
            allowed = get_beijing_service().businesses.get(case["district"], [])
        except BeijingModelUnavailable:
            return Turn({}, remembered, "clarify", "商圈名单暂不可用，已保留原房源。请稍后重试。", kb_allowed=False)
        if name not in allowed:
            return Turn({}, remembered, "clarify", f"请从{case['district']}区的样本商圈中选择一项，"
                        "单独发送“商圈改为”加商圈名称。换区请先修改行政区。", kb_allowed=False)
        notice = f"本轮核对{case['district']}区的{name}商圈。"
        if case.get("business") != name:
            if case.get("community"):
                notice += "已清除原小区。"
            case.update(business=name, community=None)
        return Turn(case, case, "sale", notice)

    # Expand a shared area unit, e.g. "比较 90 和 100 平", before binding either value.
    if _COMPARE_TERMS.search(text):
        text = re.sub(r"(\d+(?:\.\d+)?)\s*(和|与|跟|、|vs)\s*(?=" + _AREA.pattern + ")",
                      r"\1平米\2", text, flags=re.I)
    areas = list(_AREA.finditer(text))
    area = areas[0] if areas else None
    rooms = _ROOMS.search(text)
    halls = _HALLS.search(text)
    rent = _RENT_AMOUNT.search(text)
    asking = _ASKING_AMOUNT.search(text)
    reset_rent = bool(re.search(r"(?:恢复|改回|使用|用回|按)(?:全市|城市|挂牌|样本).{0,6}(?:均值|换算)|清空(?:自填)?月租", text))
    districts = [name for name in DISTRICT_NAMES if name in text]
    if len(districts) > 1:
        return Turn({}, remembered, "clarify", "这条请求涉及多个行政区，请选择其中一个房源核对。", kb_allowed=False)
    district = districts[0] if districts else None
    sale = bool(_SALE_TERMS.search(text))
    rental = bool(_RENT_TERMS.search(text) or rent or reset_rent)
    candidate = supplied.model_dump() if supplied is not None else dict(remembered)
    full_case = bool(district and area and rooms)
    if len(areas) > 1:
        if (len(areas) != 2 or not _COMPARE_TERMS.search(text) or rental or asking or _EDIT_TERMS.search(text)
                or (district and candidate and district != candidate["district"])
                or (rooms and candidate and _number(rooms[1]) != candidate["rooms"])
                or (halls and candidate and _number(halls[1]) != candidate["halls"])
                or (months and candidate and candidate["month"] not in months)
                or len(_ROOMS.findall(text)) > 1 or len(_HALLS.findall(text)) > 1):
            return Turn({}, remembered, "clarify", "请固定其他条件，只比较两个面积，例如“比较 90㎡ 和 100㎡ 的历史估值”。", kb_allowed=False)
        if not candidate and not full_case:
            return Turn({}, remembered, "clarify", NEED_PROPERTY, kb_allowed=False)
        a, b = (float(match[1]) for match in areas)
        if a == b or not (20 <= a <= 300 and 20 <= b <= 300):
            return Turn({}, remembered, "clarify", "请选择 20–300 ㎡ 内的两个不同面积。", kb_allowed=False)
        if not candidate:
            try:
                candidate = BeijingValuationRequest(
                    district=district, rooms=_number(rooms[1]), halls=_number(halls[1]) if halls else None,
                    area_sqm=a, month=next(iter(months), "2025-08"),
                ).model_dump()
            except ValidationError:
                return Turn({}, remembered, "clarify", NEED_PROPERTY, kb_allowed=False)
        return Turn({**candidate, "area_sqm": a, "other_area_sqm": b}, candidate, "compare")
    explicit_action = bool(_ACTIVE_TERMS.search(text) or _EDIT_TERMS.search(text) or full_case or rent or asking or reset_rent)
    # A saved listing is context, not a request to run a financial calculation.
    case_lookup = _CASE_TERMS.search(text) and (sale or rental) and _SOURCE_TERMS.search(text)
    if not explicit_action and _KNOWLEDGE_TERMS.search(text) and not case_lookup:
        return Turn(candidate, candidate or remembered, "knowledge")
    if not (sale or rental or image_id or area or rooms or halls or _PHOTO_TERMS.search(text)
            or _CASE_TERMS.search(text) or (months and candidate) or _EDIT_TERMS.search(text)
            or (explicit_action and _PROPERTY_WORDS.search(text))):
        return Turn(candidate, candidate or remembered, "knowledge")

    if _EDIT_TERMS.search(text) and not (rent or asking or months or district or rooms or halls or area or reset_rent):
        return Turn({}, remembered, "clarify", "请说明修改的条件和数值，例如面积改为 120 平、换成海淀区或月租改为 8500 元。", kb_allowed=False)
    if (rent and reset_rent) or any(
        match and pattern.search(text, match.end())
        for pattern, match in ((_RENT_AMOUNT, rent), (_ASKING_AMOUNT, asking))
    ):
        return Turn({}, remembered, "clarify", "请每轮指定一个月租和一个挂牌价，分轮核对两种情景。", kb_allowed=False)
    changes = {}
    if district:
        changes["district"] = district
    if area:
        changes["area_sqm"] = float(area[1])
    if rooms:
        changes["rooms"] = _number(rooms[1])
    if halls:
        changes["halls"] = _number(halls[1])
    if supplied and not _EDIT_TERMS.search(text) and any(candidate[k] != v for k, v in changes.items()):
        return Turn({}, remembered, "clarify", "文字描述与带入的房源条件不同。请确认本轮要核对哪套房源。", kb_allowed=False)
    if candidate and district and candidate["district"] != district:
        changes.update(business=None, community=None)
    if months:
        changes["month"] = next(iter(months))
    if rent or reset_rent:
        changes["monthly_rent_cny"] = _amount(rent) if rent else None
    if asking:
        changes["asking_price_cny"] = _amount(asking)
    if not candidate and not full_case and (sale or rental or changes):
        return Turn({}, remembered, "clarify", NEED_PROPERTY, kb_allowed=False)
    notice = None
    if candidate or full_case:
        before = candidate
        try:
            candidate = BeijingValuationRequest.model_validate({**candidate, **changes}).model_dump()
        except ValidationError:
            return Turn({}, remembered, "clarify", "这组房源或情景参数超出支持范围，请核对面积、户型和价格。", kb_allowed=False)
        if candidate["district"] not in DISTRICT_NAMES:
            return Turn({}, remembered, "clarify", "请选择北京支持的行政区。", kb_allowed=False)
        if before:
            notice = _describe_changes(before, candidate)
    if image_id and not (sale or rental):
        return Turn(candidate, candidate or remembered, "photo")
    if _PHOTO_TERMS.search(text) and not image_id and not (sale or rental):
        return Turn(candidate, candidate or remembered, "clarify", NEED_PHOTO, kb_allowed=False)
    if not candidate:
        return Turn({}, remembered, "clarify", NEED_PROPERTY, kb_allowed=False)
    if asking and rental and not re.search(r"估值|成交|可比|归因|shap|区间", text, re.I):
        sale = False
    if not sale and months and not _SOURCE_TERMS.search(text):
        rental = True
    if not rental and (area or rooms or halls or district or asking):
        sale = True
    intent = "overview" if sale and rental else "sale" if sale else "rent" if rental else "explore"
    if _PHOTO_TERMS.search(text) and not image_id:
        notice = NEED_PHOTO
    return Turn(candidate, candidate, intent, notice)


def plan_for(turn: Turn, message: str, image_id: str | None = None) -> list[dict]:
    plan = []
    if turn.intent == "compare":
        plan.append({"name": COMPARE, "args": turn.context, "reason": "只改建筑面积，分别核验区间、归因与可比成交"})
    if turn.intent in {"sale", "overview", "explore"}:
        plan.append({"name": SALE, "args": turn.context, "reason": "读取北京历史成交估值、TreeSHAP 和可比组"})
    if turn.intent in {"rent", "overview", "explore"}:
        plan.append({"name": RENT, "args": turn.context, "reason": "计算同期挂牌参照与当前输入的租赁情景"})
    if turn.kb_allowed and (turn.intent in {"knowledge", "blocked", "overview", "explore"} or _SOURCE_TERMS.search(message)):
        query = message
        if turn.intent == "blocked":
            query = "北京历史估值 时间留出 检验月份 当前实际报价"
        elif turn.intent == "compare":
            query = "北京历史成交 估值区间 可比成交 面积段 TreeSHAP 归因"
        elif turn.intent in {"overview", "explore"}:
            query = f"北京历史成交 估值区间 挂牌租金 口径 {message}"
        plan.append({
            "name": KNOWLEDGE,
            "args": {"question": query[:800], "category": "beijing"},
            "reason": "检索北京样本、估值或租赁口径并提供来源",
        })
    if image_id and turn.intent not in {"blocked", "clarify", "knowledge"}:
        plan.append({"name": PHOTO, "args": {"image_id": image_id}, "reason": "从本轮附带照片提取可见线索"})
    return plan


class _VerifiedContext(BaseModel, extra="forbid", strict=True):
    use_verified_context: Literal[True]


_ROUTER_LABELS = {
    SALE: "读取已确认房源的北京历史成交模型、参考区间、TreeSHAP 和可比组",
    COMPARE: "对照两个已确认的建筑面积，其他房源条件不变，保留原记录",
    RENT: "只计算已确认房源的同期挂牌租金和租金情景。改变月租不需要重做估值",
    KNOWLEDGE: "核对北京样本范围、计算口径或来源。问定义优先选择此工具",
    PHOTO: "观察本轮已经明确附带的房源照片，只产生可见线索",
}

_ROUTER_SCHEMA = {
    "type": "object",
    "properties": {"use_verified_context": {"type": "boolean", "enum": [True]}},
    "required": ["use_verified_context"],
    "additionalProperties": False,
}


def provider_plan(message: str, turn: Turn, local_plan: list[dict]) -> list[dict]:
    """Use actual Function Calling, then bind each named tool to server-owned inputs."""
    from openai import OpenAI

    allowed = {step["name"]: step for step in local_plan}
    required = set(allowed)
    # A general case has three default tools offline. Let the provider omit
    # background retrieval unless the user asked for explicit source details.
    if turn.intent == "overview" and not _SOURCE_TERMS.search(message):
        required.discard(KNOWLEDGE)
    elif turn.intent == "explore":
        required = {name for name in required if name == PHOTO}
    with OpenAI(
        api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url,
        timeout=12.0, max_retries=0,
    ) as client:
        response = complete(client, "planning",
            model=settings.deepseek_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你为北京二手住宅历史查证选择本轮工具。只调用可用函数，重复调用无效。"
                        "本轮输入和时期已由应用校验。函数只接收 use_verified_context=true，"
                        "不要改写房源、租金、时点或图片 ID。覆盖用户明确要求的内容。"
                        "仅发工具调用，所有必选工具须在一次响应中并行各调用一次，每个函数都传入相同的布尔确认参数。"
                        + "本轮必选工具为 " + (", ".join(sorted(required)) or "只选择最优先的一项，待看到工具结果再决定下一步")
                    ),
                },
                {"role": "user", "content": message},
            ],
            tools=[
                {"type": "function", "function": {
                    "name": name, "description": _ROUTER_LABELS[name],
                    "parameters": _ROUTER_SCHEMA,
                }}
                for name in allowed
            ],
            tool_choice="auto",
            temperature=0,
            max_tokens=450,
        )
    called: set[str] = set()
    selected: list[dict] = []
    for item in response.choices[0].message.tool_calls or []:
        name = item.function.name
        if name not in allowed or name in called:
            raise ValueError("无效的北京工具计划")
        _VerifiedContext.model_validate_json(item.function.arguments)
        called.add(name)
        selected.append({**allowed[name], "reason": f"DeepSeek Function Calling 选择。{allowed[name]['reason']}"})
    if not selected or not required <= called:
        raise ValueError("北京工具计划缺少本轮必需步骤")
    return selected


def review_evidence(name: str, data: dict) -> str | None:
    if name == COMPARE:
        a, b = data["first"], data["second"]
        if a["comparables"] and a["comparables"][:1] == b["comparables"][:1]:
            return "两档面积共用可比成交，补查样本分组口径"
        if not a["comparables"] or not b["comparables"]:
            return "部分面积档可比成交不足，补查分组门槛"
    if name == SALE:
        if not data["comparables"]:
            return "可比成交不足，补查分组门槛"
        if data["reliability"]["level"] == "caution":
            return "模型给出风险提示，补查历史区间适用范围"
    return None


def report_for(records: list[dict[str, Any]], turn: Turn, plan: list[dict]) -> tuple[str, list[dict]]:
    context = turn.context
    planned = {step["name"] for step in plan}
    by_name = {item["name"]: item["data"] for item in records}
    sale = by_name.get(SALE)
    pair = by_name.get(COMPARE)
    rent = by_name.get(RENT)
    knowledge = by_name.get(KNOWLEDGE, {})
    photo = by_name.get(PHOTO)
    citations = []
    lines = ["## 北京房源证据核验"]
    if turn.notice:
        lines.append(turn.notice)
    if pair:
        first, second = pair["first"], pair["second"]
        source = first["source"]
        citations.append({
            "index": 1, "title": "北京二手住宅历史成交快照", "section": "双面积情景与可比成交",
            "source_name": source["label"], "source_url": source["url"], "category": "北京历史市场",
        })
        location = " · ".join(context[key] for key in ("district", "business", "community") if context.get(key))
        lines.extend([
            "### 双面积对照 [1]",
            f"{location}，固定 {context['rooms']} 室及其余条件。第二档比第一档的历史点估计变化 "
            f"**{pair['delta_cny'] / 10000:+,.2f} 万元**。对照后保留 {turn.remembered['area_sqm']:g} ㎡ 房源。",
        ])
        for item in (first, second):
            estimate = item["estimate"]
            group = next(iter(item["comparables"]), None)
            evidence = "没有达到 5 笔门槛的可比组"
            if group:
                scope = {"community": "同小区", "business": "同商圈", "district": "同行政区"}[group["scope"]]
                evidence = f"{scope}同卧室数及面积段 {group['count']} 笔，中位数 {group['median_price_cny'] / 10000:.2f} 万元"
            lines.append(f"- **{item['input']['area_sqm']:g} ㎡** 估值 {estimate['value_cny'] / 10000:.2f} 万元，"
                         f"80% 区间 {estimate['low_cny'] / 10000:.2f}–{estimate['high_cny'] / 10000:.2f} 万元。"
                         f"{evidence}。[1]")
        if first["comparables"] and first["comparables"][:1] == second["comparables"][:1]:
            lines.append("两档落在同一可比组，以上成交样本只计一次。[1]")

        def area_part(item):
            return next(c["amount_cny"] for c in item["explanation"]["contributions"] if c["feature"] == "area_sqm")

        shift = area_part(second) - area_part(first)
        lines.append(f"TreeSHAP 中面积项变化 {shift / 10000:+.2f} 万元，其他项合计变化 "
                     f"{(pair['delta_cny'] - shift) / 10000:+.2f} 万元。模型会分摊特征间的交互影响，差额不能解释为加建的收益。[1]")
        warnings = dict.fromkeys(w for item in (first, second) for w in item["reliability"]["warnings"])
        lines.extend(f"- {warning}" for warning in warnings)
    elif COMPARE in planned:
        lines.append("未能同时核验两档面积，本轮不报告差额。请检查房源条件或模型状态。")
    if sale:
        estimate = sale["estimate"]
        location = " · ".join(context[key] for key in ("district", "business", "community") if context.get(key))
        source = sale["source"]
        citations.append({
            "index": len(citations) + 1, "title": "北京二手住宅历史成交快照",
            "section": "成交模型与可比样本", "source_name": source["label"], "source_url": source["url"],
            "category": "北京历史市场",
        })
        reference = f"[{citations[-1]['index']}]"
        scope = sale.get("reliability", {}).get("location_scope")
        scope_text = {"district": "仅行政区", "business": "选到商圈", "community": "保留原始小区信息"}.get(scope, "全样本")
        lines.extend([
            f"### 历史成交估值 {reference}",
            f"{location}，{context['area_sqm']:g} ㎡、{context['rooms']} 室。两个回看月份共用一个历史成交模型。",
            f"历史成交点估计 **{estimate['value_cny'] / 10000:,.1f} 万元**，"
            f"{estimate['nominal_pct']}% 参考区间 **{estimate['low_cny'] / 10000:,.1f}–{estimate['high_cny'] / 10000:,.1f} 万元**。"
            f"2025 年 7–8 月留出测试（{scope_text}）实测覆盖 **{estimate['observed_coverage_pct']:.2f}%**。{reference}",
        ])
        if assessment := sale.get("assessment"):
            position = {"below": "低于", "within": "落在", "above": "高于"}[assessment["position"]]
            lines.append(f"自填挂牌价 {context['asking_price_cny'] / 10000:,.2f} 万元{position}历史参考区间"
                         f"{'内' if assessment['position'] == 'within' else ''}，"
                         f"相对点估计差额为 **{assessment['difference_cny'] / 10000:+,.1f} 万元**。{reference}")
        lines.append("TreeSHAP 贡献较大的特征：" + "、".join(
            f"{item['label']}（{item['amount_cny'] / 10000:+,.1f} 万元）"
            for item in sale["explanation"]["contributions"][:3]
        ) + "。贡献值描述模型输出相对基准的组成，用于解释预测，不解释因果关系。" + reference)
        if sale["comparables"]:
            comparable = sale["comparables"][0]
            scope = {"community": "同小区", "business": "同商圈", "district": "同行政区"}.get(comparable["scope"], "同地理分组")
            lines.append(f"2025 年 1–6 月{scope}、同卧室数、{comparable['area_min']:g}–{comparable['area_max']:g} ㎡面积段有 {comparable['count']} 笔样本，"
                         f"成交中位数 {comparable['median_price_cny'] / 10000:,.1f} 万元。{reference}")
        else:
            lines.append("同户型、同面积段的可比样本不足，未展示分组中位数。")
        lines.extend(f"- {warning}" for warning in sale.get("reliability", {}).get("warnings", []))
    elif SALE in planned:
        lines.append("本轮暂未取得历史成交估值。可以查看工具轨迹，核对数据是否准备完成。")

    if rent:
        citations.append({
            "index": len(citations) + 1, "title": f"{rent['period']} 北京住宅租赁监测",
            "section": "全市住宅挂牌样本", "source_name": "中指研究院", "source_url": rent["source_url"],
            "category": "北京历史市场",
        })
        reference = f"[{citations[-1]['index']}]"
        lines.extend([
            f"### 租金参照 {reference}",
            f"{rent['period']} {rent['scope']}为 **{rent['unit_cny_sqm_month']:.2f} 元/㎡·月**，"
            f"乘以 {context['area_sqm']:g} ㎡，换算为 **{rent['area_scaled_cny_month']:,.2f} 元/月**。"
            f"该值只描述全市样本口径，单套租金需另行核实。{reference}",
        ])
        user_rent = rent["scenario_basis"] == "user"
        if user_rent:
            lines.append(f"本轮采用你输入的月租 **{rent['scenario_rent_cny_month']:,.0f} 元/月**。它是情景假设。")
        if rent["gross_yield_pct"] is not None:
            basis = "自填月租" if user_rent else "城市样本面积换算月租"
            lines.append(f"按{basis}和自填挂牌价计算，毛租金收益率为 **{rent['gross_yield_pct']:.2f}%**。"
                         f"计算过程为 {rent['scenario_rent_cny_month']:,.2f} 元 × 12 ÷ {context['asking_price_cny']:,.2f} 元。"
                         "该结果尚未计入空置、费用、融资和税费。")
    elif RENT in planned:
        lines.append("本轮暂未取得租金参照，请查看工具轨迹。")

    results = knowledge.get("results", [])
    paired = list(zip(knowledge.get("citations", []), results))
    if turn.intent == "blocked":
        paired = paired[:1]
    elif paired and turn.intent == "knowledge":
        # Include the surrounding conditions for definitions, thresholds and formulas.
        paired = [pair for pair in paired if pair[1]["score"] >= 0.8 * results[0]["score"]]
    elif paired and turn.intent in {"overview", "explore"}:
        other = next((pair for pair in paired if pair[1]["doc_id"] != results[0]["doc_id"]), None)
        if other:
            paired = [paired[0], other]
    for source, result in paired[:2]:
        if not result.get("snippet"):
            continue
        if not any(line == "### 知识库查证" for line in lines):
            lines.append("### 知识库查证")
        index = len(citations) + 1
        citations.append({**source, "index": index})
        excerpt = result.get("passage") if turn.intent == "knowledge" else None
        lines.append(f"- {excerpt or result['snippet']} [{index}]")
    if KNOWLEDGE in planned and not knowledge.get("results") and not turn.notice:
        lines.append("知识库没有找到足够的资料支持这个问题。可具体询问历史样本范围、挂牌均值口径或毛收益率公式。")

    if photo:
        mode = "远程多模态观察" if photo.get("mode") == "remote-vision" else "本地图像信号"
        lines.append(f"### 照片现场核验线索（{mode}）")
        semantic = photo.get("semantic", {})
        if photo.get("mode") == "remote-vision" and semantic.get("observations"):
            lines.extend(f"- {item}" for item in semantic["observations"][:3])
        else:
            lines.extend(f"- {item}" for item in photo.get("features", {}).get("observations", [])[:3])
        brightness = photo.get("features", {}).get("brightness")
        if isinstance(brightness, (int, float)) and context:
            orientation = {1: "含南向", 2: "无南向"}.get(context.get("orientation"), "朝向未填")
            light = "画面偏暗" if brightness < 0.45 else "画面亮度可供观察"
            advice = {
                1: "低楼层请核对前排楼栋和树木遮挡。",
                2: "中楼层请比对相邻楼栋间距与窗外遮挡。",
                3: "高楼层请核对外窗密封和逆光下的玻璃状况。",
                4: "地下室请核对采光井、通风和墙角湿痕。",
            }.get(context.get("floor_band"), "请补充楼层并核对窗外遮挡。")
            lines.append(f"- 表单记录为{orientation}，照片{light}（平均亮度 {brightness:.0%}）。"
                         f"曝光与开灯都会影响亮度，无法据此判断朝向或日照。{advice}")
            if brightness < 0.45:
                lines.append("- 优先补拍白天关灯、同角度的窗边和室内照片。")
        lines.append("现场应比对多角度原图，核查墙角、窗框与天花板，并向业主索取维修记录。照片观察不参与估值。")
    elif PHOTO in planned:
        lines.append("本轮没有取得照片观察，历史成交与租金结果仍可核对。")
    if sale or rent or pair:
        lines.append("> 北京成交模型用于 2025 年 7–8 月历史回看。真实交易请另行核对近期同类成交与在租房源。")
    return "\n\n".join(lines), citations
