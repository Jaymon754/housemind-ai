"""HouseMind AI MCP server (stdio).

Expose the business tools used by the web Agent through the official
Model Context Protocol SDK.  Start with:

    .venv/bin/python backend/mcp_server.py

Example client configuration (Claude Desktop / Cursor):

    {
      "mcpServers": {
        "housemind-ai": {
          "command": "/absolute/path/to/.venv/bin/python",
          "args": ["/absolute/path/to/backend/mcp_server.py"]
        }
      }
    }
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Literal

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp.server.fastmcp import FastMCP

from typing_extensions import TypedDict

from backend.app.agent.tools import execute_tool
from backend.app.core.ownership import consume_image_grant
from backend.app.core.database import init_db


class ImageEvidence(TypedDict):
    summary: str
    image_id: str
    mode: str
    model: str
    features: dict[str, Any]
    semantic: dict[str, Any]
    disclaimer: str


class Estimate(TypedDict):
    value_cny: float
    low_cny: float
    high_cny: float
    per_sqm_cny: int
    nominal_pct: int
    observed_coverage_pct: float


class Sale(TypedDict):
    city: Literal["北京"]
    currency: Literal["CNY"]
    input: dict[str, Any]
    source: dict[str, Any]
    estimate: Estimate
    assessment: dict[str, Any] | None
    explanation: dict[str, Any]
    comparables: list[dict[str, Any]]
    comparables_period: dict[str, str]
    reliability: dict[str, Any]


class SaleEvidence(Sale):
    summary: str


class ComparisonEvidence(TypedDict):
    summary: str
    first: Sale
    second: Sale
    delta_cny: float


class RentEvidence(TypedDict):
    summary: str
    period: Literal["2025-07", "2025-08"]
    scope: str
    unit_cny_sqm_month: float
    area_scaled_cny_month: float
    scenario_rent_cny_month: float
    scenario_basis: Literal["user", "city_sample"]
    gross_yield_pct: float | None
    source_url: str
    method_url: str
    official_reference_url: str


logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(levelname)s %(message)s")

mcp = FastMCP(
    "housemind-ai",
    instructions=(
        "HouseMind AI 的房产历史核验工具。北京支持 2025 年 7–8 月历史回看，"
        "King County 使用 2014–2015 年住宅成交样本。各工具限定市场、时期和币种。"
    ),
)


@mcp.tool()
def predict_house_price(
    zipcode: str,
    sqft_living: float = 2000,
    bedrooms: int = 3,
    bathrooms: float = 2,
    sqft_lot: float = 7200,
    floors: float = 1,
    condition: int = 3,
    grade: int = 7,
    yr_built: int = 1985,
    yr_renovated: int = 0,
    waterfront: int = 0,
    view: int = 0,
    asking_price: float | None = None,
) -> dict[str, Any]:
    """预测金县住宅成交价，返回 80% 参考区间、邮编市场与主要价格驱动。"""
    result = execute_tool(
        "predict_house_price",
        {
            "zipcode": zipcode, "sqft_living": sqft_living, "bedrooms": bedrooms,
            "bathrooms": bathrooms, "sqft_lot": sqft_lot, "floors": floors,
            "condition": condition, "grade": grade, "yr_built": yr_built,
            "yr_renovated": yr_renovated, "waterfront": waterfront, "view": view,
            "asking_price": asking_price,
        },
    )
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def explain_house_price(
    zipcode: str,
    sqft_living: float = 2000,
    bedrooms: int = 3,
    bathrooms: float = 2,
    condition: int = 3,
    grade: int = 7,
    yr_built: int = 1985,
    asking_price: float | None = None,
) -> dict[str, Any]:
    """使用 TreeSHAP 对一套房源做价格归因，并给出面积、状况、等级、翻新的反事实影响。"""
    result = execute_tool(
        "explain_house_price",
        {
            "zipcode": zipcode, "sqft_living": sqft_living, "bedrooms": bedrooms,
            "bathrooms": bathrooms, "condition": condition, "grade": grade,
            "yr_built": yr_built, "asking_price": asking_price,
        },
    )
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def analyze_market(zipcode: str) -> dict[str, Any]:
    """查询金县邮编的中位价、单价、成交量、趋势与滨水/翻新占比。"""
    return execute_tool("analyze_market", {"zipcode": zipcode})["data"]


@mcp.tool()
def calculate_investment(
    purchase_price: float,
    monthly_rent: float,
    down_payment_pct: float = 25,
    interest_rate: float = 6.5,
    loan_term_years: int = 30,
    vacancy_rate_pct: float = 5,
    property_tax_rate_pct: float = 1.0,
    insurance_annual: float = 1800,
    hoa_monthly: float = 0,
    maintenance_pct: float = 1.0,
    appreciation_pct: float = 3.0,
    holding_years: int = 5,
) -> dict[str, Any]:
    """计算出租房月供、NOI、现金流、Cap Rate、现金回报率、DSCR、IRR 与风险提示。"""
    result = execute_tool(
        "calculate_investment",
        {
            "purchase_price": purchase_price, "monthly_rent": monthly_rent,
            "down_payment_pct": down_payment_pct, "interest_rate": interest_rate,
            "loan_term_years": loan_term_years, "vacancy_rate_pct": vacancy_rate_pct,
            "property_tax_rate_pct": property_tax_rate_pct,
            "insurance_annual": insurance_annual, "hoa_monthly": hoa_monthly,
            "maintenance_pct": maintenance_pct, "appreciation_pct": appreciation_pct,
            "holding_years": holding_years,
        },
    )
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def search_property_knowledge(question: str, category: str | None = None) -> dict[str, Any]:
    """检索房产知识库，返回带来源 URL 的片段与引用，适合回答估值、交易、投资、税务与 AI 安全问题。"""
    result = execute_tool("search_property_knowledge", {"question": question, "category": category})
    return result["data"]


@mcp.tool()
def analyze_house_image(image_id: str, authorization_code: str) -> ImageEvidence:
    """只读已有分析。需上传者从 Web 照片页签发的 5 分钟一次性授权码。"""
    owner = consume_image_grant(image_id, authorization_code)
    result = execute_tool("analyze_house_image", {"image_id": image_id}, owner=owner, cached_only=True)
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def analyze_beijing_sale(
    district: str,
    area_sqm: float,
    rooms: int,
    business: str | None = None,
    community: str | None = None,
    halls: int | None = None,
    floor_band: int = 0,
    orientation: int = 0,
    month: Literal["2025-07", "2025-08"] = "2025-08",
    asking_price_cny: float | None = None,
    monthly_rent_cny: float | None = None,
) -> SaleEvidence:
    """查询北京历史成交模型区间、TreeSHAP 归因与可比记录分组。"""
    result = execute_tool("analyze_beijing_sale", {
        "district": district, "area_sqm": area_sqm, "rooms": rooms, "business": business,
        "community": community, "halls": halls, "floor_band": floor_band, "orientation": orientation,
        "month": month, "asking_price_cny": asking_price_cny, "monthly_rent_cny": monthly_rent_cny,
    })
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def compare_beijing_areas(
    district: str, area_sqm: float, other_area_sqm: float, rooms: int,
    business: str | None = None, community: str | None = None, halls: int | None = None,
    floor_band: int = 0, orientation: int = 0, month: Literal["2025-07", "2025-08"] = "2025-08",
    asking_price_cny: float | None = None, monthly_rent_cny: float | None = None,
) -> ComparisonEvidence:
    """只改变建筑面积，核对两档历史估值、区间、归因及可比成交。"""
    result = execute_tool("compare_beijing_areas", {
        "district": district, "area_sqm": area_sqm, "other_area_sqm": other_area_sqm,
        "rooms": rooms, "business": business, "community": community, "halls": halls,
        "floor_band": floor_band, "orientation": orientation, "month": month,
        "asking_price_cny": asking_price_cny, "monthly_rent_cny": monthly_rent_cny,
    })
    return {"summary": result["summary"], **result["data"]}


@mcp.tool()
def reference_beijing_rent(
    district: str,
    area_sqm: float,
    rooms: int,
    month: Literal["2025-07", "2025-08"] = "2025-08",
    asking_price_cny: float | None = None,
    monthly_rent_cny: float | None = None,
) -> RentEvidence:
    """按选定月份返回北京全市挂牌样本租金与面积换算情景。"""
    result = execute_tool("reference_beijing_rent", {
        "district": district, "area_sqm": area_sqm, "rooms": rooms, "month": month,
        "asking_price_cny": asking_price_cny, "monthly_rent_cny": monthly_rent_cny,
    })
    return {"summary": result["summary"], **result["data"]}


if __name__ == "__main__":
    init_db()
    mcp.run(transport="stdio")
