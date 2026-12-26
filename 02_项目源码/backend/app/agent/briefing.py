"""Second pass for multi-source reports. The provider can arrange, never rewrite, evidence."""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel

from ..core.provider import complete
from ..core.config import settings

# Only these server-provided phrases may appear above verified evidence.
CHANNELS = {
    "双面积对照": ("compare", "先看两档差额，再检查可比成交是否重复。", "请对照两档面积的样本范围，避免把同一组成交重复计数。"),
    "历史成交估值": ("sale", "先核对历史区间和位置精度。", "请核对同小区、同户型的近期成交，并确认面积口径一致。"),
    "租金参照": ("rent", "先分清全市挂牌参照和单套签约租金。", "请向出租方核对同户型的实际合同、空置期和费用承担。"),
    "知识库查证": ("source", "先核对来源和样本适用范围。", "请打开引用，检查统计时间和样本范围。"),
    "照片现场核验线索": ("photo", "照片只提供现场复核线索。", "请补拍同角度自然光照片，并到现场核实。"),
}


class Outline(BaseModel, extra="forbid", strict=True):
    order: list[Literal["sale", "rent", "compare", "source", "photo"]]
    action: Literal["sale", "rent", "compare", "source", "photo"]


def arrange(report: str, intent: str, focus: list[str]) -> tuple[str, dict]:
    from openai import OpenAI

    body, marker, footer = report.partition("\n\n> ")
    start, *sections = re.split(r"\n\n(?=### )", body)
    if len(sections) < 2:
        return report, {"path": "local"}
    blocks, labels, actions = {}, {}, {}
    for section in sections:
        heading = section.splitlines()[0]
        title = next(title for title in CHANNELS if heading.startswith("### " + title))
        key, lead, action = CHANNELS[title]
        if key in blocks:
            raise ValueError("重复证据段")
        blocks[key], labels[key], actions[key] = section, lead, action

    # Never transmit image bytes, property identifiers, KB passages or user text here.
    with OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url,
                timeout=10.0, max_retries=0) as client:
        reply = complete(client, "composition",
            model=settings.deepseek_model, temperature=0, max_tokens=160,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": (
                    '为首次看房者编辑核验报告，依据意图、重点和工具发现安排正文，选择一条下一步行动。'
                    '优先说明用户关注的边界及不确定性。只输出 JSON 对象，order 是全部段落键的排列，'
                    'action 是一个已有段落键。格式示例 {"order":["rent","sale"],"action":"rent"}。'
                )},
                {"role": "user", "content": json.dumps(
                    {"意图": intent, "重点与发现": focus, "段落": labels, "核验行动": actions}, ensure_ascii=False)},
            ],
        )
    outline = Outline.model_validate_json(reply.choices[0].message.content or "")
    if sorted(outline.order) != sorted(blocks) or outline.action not in blocks:
        raise ValueError("证据目录不完整")
    content = [start, "**核验重点**　" + labels[outline.order[0]]]
    content.extend(blocks[k] for k in outline.order)
    content.append("**下一步**　" + actions[outline.action])
    count = getattr(getattr(reply, "usage", None), "total_tokens", None)
    return "\n\n".join(content) + marker + footer, {
        "path": "deepseek", **outline.model_dump(), "tokens": count if type(count) is int and count > 0 else None,
    }
