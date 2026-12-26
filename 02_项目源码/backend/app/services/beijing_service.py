"""Beijing residential resale model and fixed, dated rental references."""
from __future__ import annotations

import json
from bisect import bisect_right
from functools import cached_property, lru_cache
from typing import Any

import joblib

from ml.beijing import (
    ABSOLUTE_INTERVAL_METHOD, AREA_BINS, COMMUNITY_HISTORY_STATES, FEATURES, FLOOR_NAMES, LABELS,
    MODEL_PATH, ORIENTATION_NAMES, PRICE_BANDS, PRICE_CUTS, RELATIVE_INTERVAL_METHOD,
    RENT_METHOD_URL, RENT_OFFICIAL_URL, RENT_REFERENCES, SOURCE, VALUATION_MONTHS,
    community_history_bins, feature_array, feature_matrix, predicted_price_bins, price_interval,
)

from ..schemas.requests import BeijingValuationRequest

MIN_RELIABILITY_SLICE_ROWS = 30
LOW_COVERAGE_ALERT_PCT = 75


class BeijingModelUnavailable(Exception):
    pass


def rental_reference(req: BeijingValuationRequest) -> dict:
    rent_unit, rent_url = RENT_REFERENCES[req.month]
    area_reference = round(req.area_sqm * rent_unit, 2)
    effective_rent = req.monthly_rent_cny if req.monthly_rent_cny is not None else area_reference
    return {
        "period": req.month, "scope": "北京市住宅挂牌样本均值",
        "unit_cny_sqm_month": rent_unit, "area_scaled_cny_month": area_reference,
        "source_url": rent_url, "method_url": RENT_METHOD_URL, "official_reference_url": RENT_OFFICIAL_URL,
        "scenario_rent_cny_month": effective_rent,
        "scenario_basis": "user" if req.monthly_rent_cny is not None else "city_sample",
        "gross_yield_pct": round(effective_rent * 1200 / req.asking_price_cny, 2) if req.asking_price_cny else None,
    }


class BeijingService:
    def __init__(self, artifact: dict[str, Any]):
        self.artifact = artifact
        self.booster = artifact["model"].get_booster()
        for declared in (artifact.get("feature_names"), self.booster.feature_names):
            if declared is not None and list(declared) != FEATURES:
                raise BeijingModelUnavailable("北京模型特征顺序与服务不一致。请重新生成模型。")
        if self.booster.num_features() != len(FEATURES):
            raise BeijingModelUnavailable("北京模型特征数量与服务不一致。请重新生成模型。")
        self.interval_policy = artifact.get("interval_policy") or {
            "method": ABSOLUTE_INTERVAL_METHOD,
            "offsets": artifact["interval_offsets"],
        }
        self.location_policies = artifact.get("location_policies", {})
        self.location_metrics = artifact["metrics"].get("by_location", {})
        if artifact.get("version", 1) >= 3 and (
            not {"business", "district"} <= self.location_policies.keys()
            or not {"business", "district", "community"} <= self.location_metrics.keys()
        ):
            raise BeijingModelUnavailable("北京模型缺少分层校准信息，请重新运行 make beijing-data。")
        self.geography = artifact["geography"]
        self.groups = {
            (item["scope"], item["district"], item.get("business"), item.get("community"),
             item["rooms"], item["area_band"]): item
            for item in artifact["comparables"]
        }
        self.businesses: dict[str, list[str]] = {}
        self.communities: dict[tuple[str, str], list[str]] = {}
        for district, business in sorted(self.geography[1]):
            self.businesses.setdefault(district, []).append(business)
        for district, business, community in sorted(self.geography[2]):
            self.communities.setdefault((district, business), []).append(community)

    def meta(self) -> dict:
        return {
            "available": True,
            "source": SOURCE,
            "districts": sorted(key[0] for key in self.geography[0]),
            "businesses": self.businesses,
            "floors": FLOOR_NAMES,
            "orientations": ORIENTATION_NAMES,
            "months": VALUATION_MONTHS,
            "metrics": self.artifact["metrics"],
        }

    def community_options(self, district: str, business: str) -> list[str]:
        return self.communities.get((district, business), [])

    def _levels(self, req: BeijingValuationRequest) -> list[float]:
        if (req.district,) not in self.geography[0]:
            raise ValueError("该行政区不在公开样本范围内。")
        if req.business and (req.district, req.business) not in self.geography[1]:
            raise ValueError("请选择该行政区内有历史样本的商圈。")
        if req.community and (req.district, req.business, req.community) not in self.geography[2]:
            raise ValueError("请选择该商圈内有历史样本的小区，或留空使用商圈基准。")
        level = self.artifact["city_baseline"]
        result = []
        for i, key in enumerate(((req.district,), (req.district, req.business),
                                 (req.district, req.business, req.community))):
            level = self.geography[i].get(key, (level, 0))[0]
            result.append(level)
        return result

    def _comparables(self, req: BeijingValuationRequest) -> list[dict]:
        band = bisect_right(AREA_BINS, req.area_sqm) - 1
        return [
            {**group, "area_min": AREA_BINS[band], "area_max": min(AREA_BINS[band + 1], 300)}
            for scope, business, community in (
                ("community", req.business, req.community), ("business", req.business, None), ("district", None, None),
            )
            if (group := self.groups.get((scope, req.district, business, community, req.rooms, band)))
        ]

    def _reliability(
        self, req: BeijingValuationRequest, point: float, comparables: list[dict], scope: str,
    ) -> dict:
        metrics = self.location_metrics.get(scope, self.artifact["metrics"])
        slices = metrics.get("slices", self.artifact["metrics"].get("slices", {}))
        predicted_band = PRICE_BANDS[int(predicted_price_bins(point))]
        district_slice = slices.get("district", {}).get(req.district)
        predicted_slice = slices.get("predicted_price_band", {}).get(predicted_band)
        community_rows = (
            self.geography[2].get((req.district, req.business, req.community), (0, 0))[1]
            if req.community else None
        )
        history_label = None if community_rows is None else COMMUNITY_HISTORY_STATES[int(community_history_bins(community_rows))]
        history_slice = slices.get("community_history", {}).get(history_label)
        warnings: list[str] = []
        if scope != "community" and scope not in self.location_policies:
            warnings.append("当前模型仅提供全样本区间，缺少该位置层级的校准。请运行 make beijing-data 更新。")
        if metrics.get("comparable_baseline_mae_cny", float("inf")) < metrics.get("mae_cny", 0):
            warnings.append("在该位置层级的历史测试中，可比成交基准误差更小。建议补充位置或核对可比成交组。")
        if not comparables:
            warnings.append("最近分组没有达到 5 笔门槛的可比成交，请另行核查同类房源。")
        elif req.community and comparables[0]["scope"] != "community":
            warnings.append("同小区、同卧室数与面积段的近期可比成交不足 5 笔，页面展示更广的地理分组。")
        if community_rows is not None and community_rows < 25:
            warnings.append(f"该小区的地理基准仅用到 {community_rows} 笔历史成交，估值更依赖商圈基准。")
        for label, stats in (
            (f"{req.district}区组", district_slice),
            (f"预测 {predicted_band}组", predicted_slice),
            (f"{history_label}组", history_slice),
        ):
            if stats is None:
                continue
            if stats["rows"] < MIN_RELIABILITY_SLICE_ROWS:
                warnings.append(f"{label}的历史留出测试仅 {stats['rows']} 笔，覆盖率参考有限。")
            elif stats["coverage_pct"] < LOW_COVERAGE_ALERT_PCT:
                warnings.append(
                    f"{label}的历史留出测试覆盖 {stats['coverage_pct']:.1f}%（{stats['rows']} 笔），"
                    "低于标称 80%。"
                )
        if not slices:
            warnings.append("当前模型仅记录整体覆盖，重新生成模型可查看分组验证结果。")
        return {
            "method": self.location_policies.get(scope, self.interval_policy)["method"],
            "location_scope": scope if scope in self.location_metrics else None,
            "level": "caution" if warnings else "standard",
            "warnings": warnings,
            "district_slice": district_slice,
            "predicted_price_slice": predicted_slice,
            "predicted_price_band": predicted_band,
            "community_history_rows": community_rows,
            "community_history_slice": history_slice,
        }

    def _features(self, req: BeijingValuationRequest) -> list[float]:
        return [
            req.area_sqm, req.rooms, req.halls if req.halls is not None else -1,
            req.floor_band, req.orientation, *self._levels(req),
        ]

    @cached_property
    def _numeric_forest(self) -> tuple[float, list[dict]]:
        """Read the fitted booster once per model version. Only scalar numeric trees are supported."""
        model = json.loads(self.booster.save_raw(raw_format="json"))["learner"]
        params, booster = model["learner_model_param"], model["gradient_booster"]
        if (model["objective"]["name"] != "reg:squarederror" or booster["name"] != "gbtree"
                or int(params.get("num_target", 1)) != 1):
            raise BeijingModelUnavailable("当前模型不支持浏览器推演，仍可使用完整核验。")
        trees = booster["model"]["trees"]
        if any(any(tree["split_type"]) for tree in trees):
            raise BeijingModelUnavailable("当前模型包含浏览器暂不支持的类别分支。")
        return float(params["base_score"].strip("[]")), trees

    def area_profile(self, req: BeijingValuationRequest) -> dict:
        """Resolve fixed features server-side, leaving only area splits and ordered leaf weights."""
        values = feature_array([self._features(req)])[0]
        base, trees = self._numeric_forest
        area_index = FEATURES.index("area_sqm")

        def prune(tree: dict, node: int):
            left, right = tree["left_children"][node], tree["right_children"][node]
            value = tree["split_conditions"][node]
            if left == -1:
                return value
            index = tree["split_indices"][node]
            if index == area_index:
                return [value, prune(tree, left), prune(tree, right)]
            # Both operands must be float32, especially when a feature equals the split.
            return prune(tree, left if values[index] < values.dtype.type(value) else right)

        scope = "community" if req.community else "business" if req.business else "district"
        policy = self.location_policies.get(scope, self.interval_policy)
        if policy["method"] not in (ABSOLUTE_INTERVAL_METHOD, RELATIVE_INTERVAL_METHOD):
            raise BeijingModelUnavailable("当前模型的区间校准方法暂不支持浏览器推演。")
        return {
            "base": base, "trees": [prune(tree, 0) for tree in trees],
            "policy": {"method": policy["method"], "offsets": policy["offsets"], "cuts": PRICE_CUTS},
        }

    def analyze(self, req: BeijingValuationRequest) -> dict:
        values = self._features(req)
        matrix = feature_matrix([values])
        point = float(self.booster.predict(matrix)[0])
        if point <= 0:
            raise ValueError("这组特征的历史模型输出异常，请选用更接近样本的房源参数。")
        parts = self.booster.predict(matrix, pred_contribs=True)[0]
        base = float(parts[-1])
        inputs = {**dict(zip(FEATURES, values)), "floor_band": FLOOR_NAMES[req.floor_band],
                  "orientation": ORIENTATION_NAMES[req.orientation], "halls": req.halls}
        contributions = sorted(
            ({"feature": key, "label": LABELS[key], "value": inputs[key], "amount_cny": round(float(amount), 2)}
             for key, amount in zip(FEATURES, parts[:-1])),
            key=lambda item: abs(item["amount_cny"]), reverse=True,
        )
        scope = "community" if req.community else "business" if req.business else "district"
        policy = self.location_policies.get(scope, self.interval_policy)
        metrics = self.location_metrics.get(scope, self.artifact["metrics"])
        low_bound, high_bound = price_interval(point, policy)
        low, high = round(float(low_bound)), round(float(high_bound))
        assessment = None
        if req.asking_price_cny is not None:
            position = "below" if req.asking_price_cny < low else "above" if req.asking_price_cny > high else "within"
            assessment = {"position": position, "difference_cny": round(req.asking_price_cny - point)}
        comparables = self._comparables(req)
        return {
            "city": "北京", "currency": "CNY", "input": req.model_dump(), "source": SOURCE,
            "estimate": {
                "value_cny": round(point, 2), "low_cny": low, "high_cny": high, "per_sqm_cny": round(point / req.area_sqm),
                "nominal_pct": 80, "observed_coverage_pct": metrics["coverage_pct"],
            },
            "assessment": assessment,
            "explanation": {"base_cny": round(base, 2), "contributions": contributions},
            "comparables": comparables,
            "comparables_period": {"start": "2025-01", "end": "2025-06"},
            "rental": rental_reference(req),
            "reliability": self._reliability(req, point, comparables, scope),
        }


@lru_cache(maxsize=1)
def _load_model(mtime_ns: int) -> BeijingService:
    return BeijingService(joblib.load(MODEL_PATH))


def get_beijing_service() -> BeijingService:
    try:
        return _load_model(MODEL_PATH.stat().st_mtime_ns)
    except FileNotFoundError as exc:
        raise BeijingModelUnavailable("北京市历史模型尚未生成。请运行 python -m ml.train_beijing。") from exc
