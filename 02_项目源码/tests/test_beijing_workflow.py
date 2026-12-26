from __future__ import annotations

import asyncio
import io
import json
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from PIL import Image

from backend.app.agent import beijing
from backend.app.agent import orchestrator as agent_module
from backend.app.rag import engine
from backend.app.schemas.requests import BeijingValuationRequest

CASE = BeijingValuationRequest(
    district="朝阳", business="望京", area_sqm=90, rooms=2, month="2025-08", asking_price_cny=5_000_000,
)


@pytest.mark.parametrize("question", [
    "这套房现在值多少钱？",
    "这套房的实时估价",
    "帮我查现在的市场租金",
    "按2025年8月对比现在房价",
    "按9月回看租金",
    "改成九月租金是多少？",
    "北京朝阳2026年11月成交价是多少？",
    "上海这套房能卖多少钱？",
])
def test_scope_has_priority_over_attached_and_saved_case(question):
    previous = CASE.model_dump()
    turn = beijing.resolve_turn(question, CASE, previous)
    assert turn.intent == "blocked"
    assert turn.remembered == previous
    assert not {beijing.SALE, beijing.RENT, beijing.PHOTO} & {
        step["name"] for step in beijing.plan_for(turn, question, "unused-image")
    }


@pytest.mark.parametrize("question", ["上海 90㎡ 二手房估值", "预算500万元，买这套房合适吗？"])
def test_unsupported_market_is_never_valued_as_king_county(question):
    turn = beijing.resolve_turn(question, None, None)
    assert turn is not None
    assert turn.intent in {"clarify", "blocked"}
    assert beijing.plan_for(turn, question) == []


@pytest.mark.parametrize("message", [
    "比较 90㎡、95㎡、100㎡", "比较 90㎡ 和 90㎡", "比较 18㎡ 和 100㎡",
    "比较 90㎡ 和 100㎡ 的当前房价", "比较 90㎡两室 和 100㎡三室",
    "比较 90㎡ 和 100㎡ 的租金", "比较 90㎡ 和 100㎡，换成海淀区",
])
def test_invalid_or_ambiguous_comparison_never_mutates_case(message):
    turn = beijing.resolve_turn(message, CASE, None)
    assert turn.intent in {"clarify", "blocked"}
    assert turn.remembered == CASE.model_dump()
    assert not any(step["name"] in {beijing.COMPARE, beijing.SALE} for step in beijing.plan_for(turn, message))


def test_comparison_accepts_shared_area_unit_and_keeps_unrelated_original_area():
    turn = beijing.resolve_turn("比较 80.5 和 100 平的历史估值", None, CASE.model_dump())
    assert turn.intent == "compare"
    assert turn.context["area_sqm"] == 80.5
    assert turn.context["other_area_sqm"] == 100
    assert turn.remembered == CASE.model_dump()


def test_rent_change_and_knowledge_question_only_run_relevant_tools():
    previous = CASE.model_dump()
    prompt = "按 2025 年 7 月回看，把月租改为 8000 元"
    turn = beijing.resolve_turn(prompt, None, previous)
    assert turn.intent == "rent"
    assert turn.context == {**previous, "month": "2025-07", "monthly_rent_cny": 8000}
    assert [step["name"] for step in beijing.plan_for(turn, prompt)] == [beijing.RENT]

    prompt = "挂牌租金和实际签约租金有何区别？"
    turn = beijing.resolve_turn(prompt, None, previous)
    assert turn.intent == "knowledge"
    assert [step["name"] for step in beijing.plan_for(turn, prompt)] == [beijing.KNOWLEDGE]

    prompt = "核对北京朝阳 90㎡2室在 2025-08 的成交和租金"
    turn = beijing.resolve_turn(prompt, None, None)
    assert turn.intent == "overview"
    assert turn.context["area_sqm"] == 90


def test_only_explicit_changes_are_carried_across_turns():
    original = {**CASE.model_dump(), "community": "示例小区"}
    changed = beijing.resolve_turn("把面积改为120平，三室一厅，重新估值", None, original)
    assert changed.intent == "sale"
    assert changed.remembered == {**original, "area_sqm": 120, "rooms": 3, "halls": 1}
    moved = beijing.resolve_turn("换成海淀区，估值多少？", None, changed.remembered)
    assert moved.remembered == {**changed.remembered, "district": "海淀", "business": None, "community": None}
    rent = beijing.resolve_turn("按七月，月租按8,500算，收益率呢？", None, moved.remembered)
    assert rent.intent == "rent"
    assert rent.remembered == {**moved.remembered, "month": "2025-07", "monthly_rent_cny": 8500}
    for invalid in ("月租改成-100", "换成-2室", "面积改为330平", "换成海淀区或朝阳区", "把面积改为很多"):
        rejected = beijing.resolve_turn(invalid, None, rent.remembered)
        assert rejected.intent == "clarify"
        assert rejected.remembered == rent.remembered
    reset = beijing.resolve_turn("恢复全市挂牌均值换算的月租", None, rent.remembered)
    assert reset.remembered == {**rent.remembered, "monthly_rent_cny": None}
    assert original["area_sqm"] == 90


@pytest.mark.parametrize("supplied", [None, CASE])
def test_beijing_knowledge_routing_and_cited_passages(supplied):
    from backend.app.agent.tools import execute_tool
    from ml.evaluate_beijing_rag import GOLD

    for question, target in GOLD:
        turn = beijing.resolve_turn(question, supplied, None, force_beijing=True)
        plan = beijing.plan_for(turn, question)
        assert [step["name"] for step in plan] == [beijing.KNOWLEDGE], question
        record = execute_tool(beijing.KNOWLEDGE, plan[0]["args"])
        text, sources = beijing.report_for([{"name": beijing.KNOWLEDGE, **record}], turn, plan)
        if not target:
            assert not sources
            continue
        result = next(item for item in record["data"]["results"] if (item["doc_id"], item["section"]) == target)
        source = next(item for item in sources if item["section"] == target[1])
        assert source["source_url"] == result["source_url"]
        assert result["passage"] in text and f"[{source['index']}]" in text


def test_beijing_retrieval_challenge_rejects_unrelated_administrative_questions():
    from ml.evaluate_beijing_rag import CHALLENGE, evaluate

    report = evaluate(CHALLENGE)
    assert not report["top1_misses"]["bm25"], report["top1_misses"]["bm25"]
    for question, expected in CHALLENGE:
        if expected is not None:
            continue
        turn = beijing.resolve_turn(question, CASE, None)
        assert [step["name"] for step in beijing.plan_for(turn, question)] == [beijing.KNOWLEDGE]


class _ToolClient:
    def __init__(self, calls, captures):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))
        self.calls = calls
        self.captures = captures

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def create(self, **options):
        self.captures.update(options)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=[
            SimpleNamespace(function=SimpleNamespace(name=name, arguments=arguments))
            for name, arguments in self.calls
        ]))])


def test_provider_tool_choice_uses_server_owned_parameters(monkeypatch):
    captures = {}
    local = beijing.resolve_turn("把月租改为8000元", CASE, None)
    plan = beijing.plan_for(local, "把月租改为8000元")
    calls = [(beijing.RENT, '{"use_verified_context":true}')]
    monkeypatch.setattr("openai.OpenAI", lambda **_: _ToolClient(calls, captures))
    planned = beijing.provider_plan("把月租改为8000元", local, plan)
    assert planned[0]["args"]["monthly_rent_cny"] == 8000
    assert planned[0]["args"]["district"] == "朝阳"
    assert [tool["function"]["name"] for tool in captures["tools"]] == [beijing.RENT]
    assert "望京" not in str(captures["messages"])

    calls[0] = (beijing.RENT, '{"use_verified_context":true,"monthly_rent_cny":2}')
    with pytest.raises(ValidationError):
        beijing.provider_plan("把月租改为8000元", local, plan)
    calls[0] = ("predict_house_price", '{"use_verified_context":true}')
    with pytest.raises(ValueError):
        beijing.provider_plan("把月租改为8000元", local, plan)


def test_provider_may_select_a_subset_for_an_open_ended_case(monkeypatch):
    captures = {}
    prompt = "这套房该先核对哪一项？"
    turn = beijing.resolve_turn(prompt, CASE, None)
    options = beijing.plan_for(turn, prompt)
    assert {step["name"] for step in options} == {beijing.SALE, beijing.RENT, beijing.KNOWLEDGE}
    monkeypatch.setattr("openai.OpenAI", lambda **_: _ToolClient([
        (beijing.KNOWLEDGE, '{"use_verified_context":true}'),
    ], captures))
    assert [step["name"] for step in beijing.provider_plan(prompt, turn, options)] == [beijing.KNOWLEDGE]


def _sse(response):
    events = []
    for block in response.text.strip().split("\n\n"):
        lines = block.splitlines()
        if len(lines) == 2 and lines[0].startswith("event: ") and lines[1].startswith("data: "):
            events.append((lines[0][7:], json.loads(lines[1][6:])))
    return events


def test_agent_online_and_offline_modes_report_real_path(client, monkeypatch):
    monkeypatch.setattr(agent_module, "settings", replace(agent_module.settings, deepseek_api_key="test-only"))
    monkeypatch.setattr(beijing, "provider_plan", lambda _, __, plan: plan)
    request = {"message": "把月租改为8000元", "beijing": CASE.model_dump()}
    online = _sse(client.post("/api/agent/stream", json=request))
    assert next(event["mode"] for kind, event in online if kind == "done") == "beijing-deepseek"
    assert [event["name"] for kind, event in online if kind == "tool_result"] == [beijing.RENT]

    def timeout(*_):
        raise TimeoutError

    monkeypatch.setattr(beijing, "provider_plan", timeout)
    offline = _sse(client.post("/api/agent/stream", json=request))
    assert any(kind == "status" and event["stage"] == "fallback" for kind, event in offline)
    assert next(event["mode"] for kind, event in offline if kind == "done") == "beijing-local-fallback"
    on_rent = next(event["data"] for kind, event in online if kind == "tool_result")
    off_rent = next(event["data"] for kind, event in offline if kind == "tool_result")
    assert on_rent == off_rent


def test_beijing_picture_is_a_local_observation_separate_from_valuation(client):
    picture = io.BytesIO()
    Image.new("RGB", (160, 160), color="#afb4aa").save(picture, format="JPEG")
    uploaded = client.post("/api/vision/upload", files={"file": ("room.jpg", picture.getvalue(), "image/jpeg")})
    assert uploaded.status_code == 200
    response = client.post("/api/agent/stream", json={
        "market": "beijing", "message": "看一下这张房源照片",
        "image_id": uploaded.json()["image_id"], "beijing": CASE.model_dump(),
    })
    assert response.status_code == 200
    events = _sse(response)
    assert [item["name"] for kind, item in events if kind == "tool_result"] == [beijing.PHOTO]
    photo = next(event["data"] for kind, event in events if kind == "tool_result")
    assert photo["mode"] == "local-vision"
    assert "confidence" not in photo["semantic"]
    text = "".join(event["text"] for kind, event in events if kind == "token")
    assert "照片观察不参与估值" in text


def test_rag_does_not_call_provider_without_retrieved_evidence(monkeypatch):
    service = engine.get_rag_service()
    monkeypatch.setattr(engine, "settings", replace(engine.settings, deepseek_api_key="test-only"))

    def unexpected(*_):
        pytest.fail("没有检索证据时不应使用外部生成")

    monkeypatch.setattr(service, "_llm_answer", unexpected)
    answer = service.answer("明天北京会下雨吗？", category="beijing")
    assert answer["mode"] == "local-no-evidence"
    assert answer["citations"] == []


def test_rag_checks_exact_quote_against_selected_body():
    quote = "历史情景的毛租金收益率为月租乘十二再除以用户输入的历史挂牌总价。"
    results = [{"content": f"租赁知识标题\n\n{quote}"}, {"content": "其他主题资料\n\n可比样本只反映发布方覆盖的记录。"}]
    valid = json.dumps({"selections": [{"source": 1, "quote": quote}]})
    assert engine._verify_quotes(valid, results) == [(1, quote)]
    wrong_source = json.dumps({"selections": [{"source": 2, "quote": quote}]})
    with pytest.raises(ValueError, match="选定来源"):
        engine._verify_quotes(wrong_source, results)
    fabricated = json.dumps({"selections": [{"source": 1, "quote": "每个地区的毛租金收益率在每个月的数值恒定。"}]})
    with pytest.raises(ValueError, match="选定来源"):
        engine._verify_quotes(fabricated, results)


def test_mcp_stdio_lists_and_executes_real_beijing_rent_tool(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def check():
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "backend.mcp_server"],
            cwd=Path(__file__).resolve().parents[1],
            env={
                "HOUSEMIND_RUNTIME_DIR": str(tmp_path),
                "DATABASE_URL": f"sqlite:///{tmp_path / 'mcp.db'}",
                "DEEPSEEK_API_KEY": "",
                "VISION_API_KEY": "",
            },
        )
        async with stdio_client(server) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                listed = await session.list_tools()
                assert {beijing.SALE, beijing.RENT, beijing.COMPARE} <= {tool.name for tool in listed.tools}
                schemas = {tool.name: tool.outputSchema for tool in listed.tools}
                assert "estimate" in schemas[beijing.SALE]["properties"]
                assert "scenario_basis" in schemas[beijing.RENT]["properties"]
                assert "semantic" in schemas[beijing.PHOTO]["properties"]
                unauthorized = await session.call_tool(beijing.PHOTO, arguments={"image_id": "unknown"})
                assert unauthorized.isError
                from ml.beijing import MODEL_PATH
                if MODEL_PATH.exists():
                    pair = await session.call_tool(beijing.COMPARE, arguments={
                        **CASE.model_dump(), "other_area_sqm": 100,
                    })
                    assert not pair.isError
                    assert pair.structuredContent["second"]["input"]["area_sqm"] == 100
                result = await session.call_tool(beijing.RENT, arguments={
                    "district": "朝阳", "area_sqm": 90, "rooms": 2, "month": "2025-07",
                })
                assert not result.isError
                assert result.structuredContent["period"] == "2025-07"
                assert result.structuredContent["unit_cny_sqm_month"] == 84.88

    asyncio.run(asyncio.wait_for(check(), timeout=20))


def test_adaptive_evidence_and_photo_context(client):
    from ml.beijing import MODEL_PATH
    if not MODEL_PATH.exists():
        pytest.skip("Missing Beijing model")
    events = _sse(client.post("/api/agent/stream", json={
        "message": "比较90平和91平的历史估值", "beijing": CASE.model_dump(),
    }))
    assert [e["name"] for kind, e in events if kind == "tool_result"] == [beijing.COMPARE, beijing.KNOWLEDGE]
    assert any(e.get("stage") == "recheck" for _, e in events if isinstance(e, dict))
    turn = beijing.resolve_turn("核查照片", CASE.model_copy(update={"orientation": 1, "floor_band": 1}), None, image_id="room")
    text, _ = beijing.report_for([{"name": beijing.PHOTO, "data": {"features": {"brightness": 0.26}}}], turn, [])
    assert all(word in text for word in ("含南向", "低楼层", "画面偏暗", "照片观察不参与估值"))


@pytest.mark.parametrize("order", [["rent", "sale"], ["rent", "rent"], ["rent"], ["sale", "rent", "unknown"]])
def test_briefing_permutation_and_minimal_disclosure(monkeypatch, order):
    import openai
    from backend.app.agent import briefing

    report = "## 北京房源证据核验\n\n### 历史成交估值 [1]\n\n望京 500 万 [1]\n\n### 租金参照 [2]\n\n全市口径 [2]\n\n> 历史回看"
    def create(**kwargs):
        assert "望京" not in str(kwargs) and "500 万" not in str(kwargs)
        answer = json.dumps({"order": order, "action": "rent"})
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))], usage=SimpleNamespace(total_tokens=123))
    stub = _ToolClient([], {})
    stub.chat.completions.create = create
    monkeypatch.setattr(openai, "OpenAI", lambda **kwargs: stub)
    if order != ["rent", "sale"]:
        with pytest.raises(ValueError):
            briefing.arrange(report, "overview", [])
        return
    text, detail = briefing.arrange(report, "overview", [])
    assert detail["tokens"] == 123 and text.index("租金参照") < text.index("望京 500 万 [1]")
    assert text.endswith("> 历史回看") and text.count("全市口径 [2]") == 1


def test_compose_timeout_preserves_checked_evidence(client, monkeypatch):
    from ml.beijing import MODEL_PATH
    if not MODEL_PATH.exists():
        pytest.skip("Missing Beijing model")
    monkeypatch.setattr(agent_module, "settings", replace(agent_module.settings, deepseek_api_key="test-only"))
    monkeypatch.setattr(beijing, "provider_plan", lambda _, __, plan: plan)
    def timeout(*args):
        raise TimeoutError
    monkeypatch.setattr(agent_module.briefing, "arrange", timeout)
    events = _sse(client.post("/api/agent/stream", json={
        "message": "核对北京案例的历史成交和租金，提供来源", "beijing": CASE.model_dump(),
    }))
    done = next(e for kind, e in events if kind == "done")
    assert done["composition"]["path"] == "local-fallback"
    content = "".join(e["text"] for kind, e in events if kind == "token")
    assert "历史成交估值" in content and "租金参照" in content
