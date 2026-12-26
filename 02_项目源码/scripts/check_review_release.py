"""Check the national-review workflow on a running HouseMind instance."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener

CASE = {
    "district": "朝阳", "business": "望京", "area_sqm": 90, "rooms": 2, "halls": 1,
    "floor_band": 2, "orientation": 1, "month": "2025-08", "asking_price_cny": 5_000_000,
}


def check(base: str, require_online: bool) -> dict:
    opener = build_opener(HTTPCookieProcessor(CookieJar()))
    base = base.rstrip("/")

    def open_api(path: str, body: dict | None = None):
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        return opener.open(Request(f"{base}/api{path}", data=data, headers={"Content-Type": "application/json"}), timeout=30)

    started = time.perf_counter()
    with open_api("/ready") as response:
        readiness = json.load(response)
    with open_api("/beijing/analyze", CASE) as response:
        result = json.load(response)
    estimate, shap = result["estimate"], result["explanation"]
    shap_delta = abs(estimate["value_cny"] - shap["base_cny"] - sum(row["amount_cny"] for row in shap["contributions"]))
    if result["currency"] != "CNY" or shap_delta >= 15 or not result["comparables"]:
        raise ValueError("估值、TreeSHAP 或可比成交校验失败")
    if result["rental"]["period"] != CASE["month"]:
        raise ValueError("租金时期与案例不一致")
    with open_api("/beijing/area-profile", {**CASE, "asking_price_cny": None}) as response:
        profile = json.load(response)
    if not profile.get("trees") or not profile.get("policy", {}).get("offsets"):
        raise ValueError("缺少面积推演分支或校准参数")
    with open_api("/mcp/manifest") as response:
        if "compare_beijing_areas" not in {item["name"] for item in json.load(response)["tools"]}:
            raise ValueError("缺少双面积对照工具")
    tools = []
    citations = []
    conversation_id = None
    mode = None
    with open_api("/agent/stream", {
        "message": "核对这个北京历史案例的成交、租金和来源，说明区间与可比证据。",
        "market": "beijing", "beijing": CASE,
    }) as response:
        event = None
        for raw_line in response:
            line = raw_line.decode("utf-8")
            if line.startswith("event: "):
                event = line[7:].strip()
            elif line.startswith("data: "):
                data = json.loads(line[6:])
                if event == "tool_result":
                    tools.append(data["name"])
                elif event == "citations":
                    citations = data
                elif event == "done":
                    mode, conversation_id = data["mode"], data["conversation_id"]
                    break
    expected = {"analyze_beijing_sale", "reference_beijing_rent", "search_property_knowledge"}
    if not conversation_id or not expected.issubset(tools) or not citations:
        raise ValueError(f"工具链证据不完整，返回工具 {tools}")
    if require_online and mode != "beijing-deepseek":
        raise ValueError(f"北京远程 Agent 未成功完成，实际模式 {mode}")
    with open_api(f"/agent/conversations/{conversation_id}") as response:
        history = json.load(response)
    if not history.get("messages", [])[-1].get("meta", {}).get("tool_records"):
        raise ValueError("刷新后无法核对工具轨迹")
    meta = history["messages"][-1]["meta"]
    composition = meta.get("composition", {})
    if require_online and composition.get("path") != "deepseek":
        raise ValueError("在线编排未通过校验，请检查模型配置与网络后重试")
    return {
        "composition": composition, "provider": meta.get("provider"), "calls": meta.get("provider_calls", []),
        "version": readiness["version"], "mode": mode, "tools": tools, "citations": len(citations),
        "area_trees": len(profile["trees"]),
        "estimate_cny": estimate["value_cny"], "interval_cny": [estimate["low_cny"], estimate["high_cny"]],
        "shap_additivity_error_cny": round(shap_delta, 3), "elapsed_seconds": round(time.perf_counter() - started, 2),
    }


def check_vision(base: str) -> dict:
    """Explicit opt-in. Never read user images or their upload directory."""
    import httpx
    sample = Path(__file__).resolve().parents[1] / "frontend/public/demo/interior.jpg"
    started = time.perf_counter()
    with httpx.Client(base_url=base.rstrip("/") + "/api/vision/", timeout=45) as client:
        upload = client.post("upload", files={"file": ("demo.jpg", sample.read_bytes(), "image/jpeg")},
                             data={"remote_consent": "true"}).raise_for_status().json()
        result = client.post("analyze", json={"image_id": upload["image_id"]}).raise_for_status().json()
    if result["mode"] != "remote-vision" or not result["semantic"].get("observations"):
        raise ValueError("远程视觉未通过，实际模式 " + result["mode"])
    return {"mode": result["mode"], "model": result["model"], "calls": result.get("provider_calls", []),
            "observations": len(result["semantic"]["observations"]), "elapsed_seconds": round(time.perf_counter()-started, 2)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--require-online", action="store_true", help="Require the configured, metered DeepSeek provider.")
    parser.add_argument("--vision-demo", action="store_true", help="允许将内置客厅样图发给已配置的计费视觉服务")
    args = parser.parse_args()
    try:
        result = check(args.url, args.require_online)
        if args.vision_demo:
            result["vision"] = check_vision(args.url)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except HTTPError as error:
        raise SystemExit(f"HTTP {error.code}: {error.read(1024).decode('utf-8', errors='replace')}") from error
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
