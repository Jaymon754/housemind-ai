"""Prepare the local Beijing historical valuation model from a pinned snapshot."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path
from urllib.request import urlopen

import joblib
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.metrics import mean_absolute_error, r2_score

from ml.beijing import (
    ABSOLUTE_INTERVAL_METHOD, AREA_BINS, COMMUNITY_HISTORY_STATES, DATA_DIR, FEATURES, FLOOR_NAMES,
    PRICE_BANDS, RELATIVE_INTERVAL_METHOD, SOURCE, SOURCE_SHA256, SOURCE_URL,
    community_history_bins, feature_array, feature_matrix, predicted_price_bins, price_interval,
)

QUERY = """
SELECT d.name AS district, b.name AS business, c.name AS community,
       t.sale_date, t.area, t.sale_price, l.name AS layout, f.name AS floor, o.name AS facing
FROM transactions t
JOIN communities c ON t.community_id=c.id
JOIN business_areas b ON c.business_area_id=b.id
JOIN districts d ON b.district_id=d.id
JOIN layouts l ON t.layout_id=l.id
JOIN floors f ON t.floor_id=f.id
JOIN orientations o ON t.orientation_id=o.id
"""
LEVELS = ("district", "business", "community")
COMPARABLE_START = 20250101
CALIBRATION_START = 20250501
TEST_START = 20250701
FEATURE_START = 20240101
MIN_COMPARABLE_ROWS = 5
MIN_INTERVAL_CALIBRATION_ROWS = 200


def fetch_source(path: Path) -> Path:
    if path.exists():
        return path
    temporary = path.with_suffix(".download")
    with urlopen(SOURCE_URL, timeout=60) as response, temporary.open("wb") as destination:
        data = response.read(35_000_001)
        if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
            raise ValueError("公开成交快照校验失败")
        destination.write(data)
    temporary.replace(path)
    return path


def load_data(path: Path) -> tuple[pd.DataFrame, int]:
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != SOURCE_SHA256:
            raise ValueError("SQLite 与固定公开快照的 SHA-256 不匹配")
    with sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True) as connection:
        frame = pd.read_sql_query(QUERY, connection)
    raw_count = len(frame)
    # Upstream stores area in hundredths of a square meter and total price
    # in hundredths of 万元. Recompute the price per m² from the two fields.
    frame["area_sqm"] = frame["area"] / 100
    frame["price"] = frame["sale_price"] * 100
    frame["unit_price"] = frame["price"] / frame["area_sqm"]
    frame["rooms"] = pd.to_numeric(frame["layout"].str.extract(r"^(\d+)室")[0])
    frame["halls"] = pd.to_numeric(frame["layout"].str.extract(r"(\d+)厅")[0]).fillna(-1)
    frame["floor_band"] = frame["floor"].str.extract(r"(低楼层|中楼层|高楼层|地下室)")[0].map(
        {name: i for i, name in enumerate(FLOOR_NAMES)}
    ).fillna(0)
    facing = frame["facing"].fillna("")
    frame["orientation"] = np.select([facing.str.contains("南"), facing.str.contains("[东西北]")], [1, 2], default=0)
    frame = frame.loc[
        frame["area_sqm"].between(20, 300)
        & frame["price"].between(100_000, 50_000_000)
        & frame["unit_price"].between(3_000, 200_000)
        & frame["rooms"].between(1, 10)
        & frame["halls"].between(-1, 8)
    ].copy()
    return frame, raw_count


def encoding(frame: pd.DataFrame) -> tuple[float, list[dict]]:
    """Use only transactions published before the model-fit period."""
    city = float(frame["unit_price"].median())
    maps = []
    for i, level in enumerate(LEVELS):
        keys = list(LEVELS[: i + 1])
        grouped = frame.groupby(keys)["unit_price"].agg(["median", "size"])
        result = {}
        for key, point in grouped.iterrows():
            key = key if isinstance(key, tuple) else (key,)
            fallback = maps[-1].get(key[:-1], (city, 0))[0] if maps else city
            count = int(point["size"])
            value = (point["median"] * count + fallback * 25) / (count + 25)
            result[key] = (round(float(value), 2), count)
        maps.append(result)
    return city, maps


def features(frame: pd.DataFrame, city: float, maps: list[dict]) -> pd.DataFrame:
    result = frame[FEATURES[:5]].copy()
    prior = np.full(len(frame), city)
    for i, level in enumerate(LEVELS):
        keys = list(LEVELS[:i + 1])
        mapped = np.array([maps[i].get(key, (np.nan, 0))[0] for key in frame[keys].itertuples(index=False, name=None)])
        prior = np.where(np.isnan(mapped), prior, mapped)
        result[f"{level}_level"] = prior
    return result.astype("float32")


def comparable_groups(frame: pd.DataFrame) -> list[dict]:
    recent = frame[frame["sale_date"].between(COMPARABLE_START, TEST_START - 1)].copy()
    recent["area_band"] = np.searchsorted(AREA_BINS, recent["area_sqm"], side="right") - 1
    result = []
    for depth, level in enumerate(("city", *LEVELS)):
        keys = list(LEVELS[:depth]) + ["rooms", "area_band"]
        grouped = recent.groupby(keys).agg(
            count=("price", "size"), median_price_cny=("price", "median"), median_unit_cny=("unit_price", "median"),
        )
        for key, row in grouped[grouped["count"] >= MIN_COMPARABLE_ROWS].iterrows():
            result.append({
                **dict(zip(keys, (*key[:-2], int(key[-2]), int(key[-1])))),
                "scope": level,
                "count": int(row["count"]),
                "median_price_cny": round(float(row["median_price_cny"])),
                "median_unit_cny": round(float(row["median_unit_cny"])),
            })
    return result


def comparable_baseline(frame: pd.DataFrame, groups: list[dict], fallback: np.ndarray) -> tuple[np.ndarray, dict]:
    """Use pre-test comparable groups, deepest valid geography first."""
    index = {
        tuple(group[level] for level in LEVELS if level in group) + (group["rooms"], group["area_band"]):
            group["median_unit_cny"]
        for group in groups
    }
    bands = np.searchsorted(AREA_BINS, frame["area_sqm"], side="right") - 1
    columns = [*LEVELS, "rooms", "area_sqm"]
    scopes = ("city", *LEVELS)
    matched_counts = {scope: 0 for scope in (*reversed(scopes), "historical_district")}
    prices = fallback.astype(float, copy=True)
    for i, (location, band) in enumerate(zip(frame[columns].itertuples(index=False, name=None), bands)):
        *geo, rooms, area = location
        for depth in range(len(LEVELS), -1, -1):
            key = (*geo[:depth], int(rooms), int(band))
            if key in index:
                prices[i] = index[key] * area
                matched_counts[scopes[depth]] += 1
                break
        else:
            matched_counts["historical_district"] += 1
    return prices, matched_counts


def _quantile_offsets(errors: np.ndarray) -> list[float]:
    lower, upper = np.quantile(errors, [0.10, 0.90])
    return [min(float(lower), 0.0), max(float(upper), 0.0)]


def calibrate_intervals(truth: np.ndarray, predictions: np.ndarray) -> tuple[dict, dict]:
    absolute = {
        "method": ABSOLUTE_INTERVAL_METHOD,
        "offsets": _quantile_offsets(truth - predictions),
    }
    # Absolute errors grow with a property's price. Estimate multiplicative
    # offsets within predefined estimated-price bands using calibration rows only.
    if np.any(predictions <= 0):
        raise ValueError("区间校准集含非正点估计，无法计算对数残差。")
    errors = np.log(truth / predictions)
    bands = predicted_price_bins(predictions)
    offsets = []
    counts = []
    for i, _ in enumerate(PRICE_BANDS):
        values = errors[bands == i]
        counts.append(int(values.size))
        offsets.append(_quantile_offsets(values if values.size >= MIN_INTERVAL_CALIBRATION_ROWS else errors))
    relative = {
        "method": RELATIVE_INTERVAL_METHOD,
        "offsets": offsets,
        "calibration_rows": dict(zip(PRICE_BANDS, counts)),
    }
    return absolute, relative


def slice_metrics(
    truth: np.ndarray, predicted: np.ndarray, low: np.ndarray, high: np.ndarray, groups,
) -> dict:
    results = {}
    for label in sorted(set(groups)):
        mask = groups == label
        results[str(label)] = interval_metrics(truth[mask], predicted[mask], low[mask], high[mask])
    return results


def interval_metrics(truth: np.ndarray, predicted: np.ndarray, low: np.ndarray, high: np.ndarray) -> dict:
    covered = (truth >= low) & (truth <= high)
    return {
        "rows": int(truth.size),
        "mae_cny": round(float(mean_absolute_error(truth, predicted)), 2),
        "coverage_pct": round(float(covered.mean() * 100), 2),
        "median_width_cny": round(float(np.median(high - low))),
    }


def calibrate_location_levels(
    booster: xgb.Booster, city: float, maps: list[dict], groups: list[dict],
    calibration: pd.DataFrame, test: pd.DataFrame, original_policy: dict,
) -> tuple[dict, dict]:
    """Replay the information available to a user at each coarser location level."""
    policies, metrics = {}, {}
    truth = test["price"].to_numpy()
    for scope, hidden in (("district", ("business", "community")), ("business", ("community",))):
        mask = dict.fromkeys(hidden)
        cal_x = features(calibration.assign(**mask), city, maps)
        cal_predictions = booster.predict(feature_matrix(cal_x, nthread=4))
        policy = {
            "method": ABSOLUTE_INTERVAL_METHOD,
            "offsets": _quantile_offsets(calibration["price"].to_numpy() - cal_predictions),
        }
        policies[scope] = policy
        # Evaluate only after fixing the offsets, including a baseline with identical inputs.
        masked = test.assign(**mask)
        test_x = features(masked, city, maps)
        predictions = booster.predict(feature_matrix(test_x, nthread=4))
        fallback = test_x["district_level"].to_numpy() * test_x["area_sqm"].to_numpy()
        comparable, _ = comparable_baseline(masked, groups, fallback)
        low, high = price_interval(predictions, policy)
        previous = interval_metrics(truth, predictions, *price_interval(predictions, original_policy))
        metrics[scope] = {
            **interval_metrics(truth, predictions, low, high),
            "uncalibrated_coverage_pct": previous["coverage_pct"],
            "comparable_baseline_mae_cny": round(float(mean_absolute_error(truth, comparable)), 2),
            "slices": {
                "district": slice_metrics(truth, predictions, low, high, masked["district"].to_numpy()),
                "predicted_price_band": slice_metrics(
                    truth, predictions, low, high, np.asarray(PRICE_BANDS)[predicted_price_bins(predictions)],
                ),
            },
        }
    return policies, metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="本地固定公开快照 SQLite。省略时下载并校验。")
    parser.add_argument("--output-dir", type=Path, default=DATA_DIR)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    source = args.source or fetch_source(args.output_dir / "transactions.sqlite3")
    frame, raw_count = load_data(source)
    reference = frame[frame["sale_date"].between(20200101, FEATURE_START - 1)]
    fit = frame[frame["sale_date"].between(FEATURE_START, CALIBRATION_START - 1)]
    calibration = frame[frame["sale_date"].between(CALIBRATION_START, TEST_START - 1)]
    test = frame[frame["sale_date"] >= TEST_START]
    print(f"Raw {raw_count:,}; filtered {len(frame):,}; reference/fit/calibration/test "
          f"{len(reference):,}/{len(fit):,}/{len(calibration):,}/{len(test):,}", flush=True)
    city, maps = encoding(reference)
    model = xgb.XGBRegressor(
        n_estimators=420, max_depth=7, learning_rate=0.055, min_child_weight=12,
        subsample=0.9, colsample_bytree=0.95, tree_method="hist",
        objective="reg:squarederror", random_state=42, n_jobs=4,
    )
    model.fit(feature_array(features(fit, city, maps)), fit["price"].to_numpy())
    booster = model.get_booster()
    booster.feature_names = FEATURES
    calibration_predictions = booster.predict(feature_matrix(features(calibration, city, maps), nthread=4))
    absolute_policy, relative_policy = calibrate_intervals(
        calibration["price"].to_numpy(), calibration_predictions,
    )
    test_x = features(test, city, maps)
    predicted = booster.predict(feature_matrix(test_x, nthread=4))
    truth = test["price"].to_numpy()
    old_baseline = test_x["district_level"].to_numpy() * test_x["area_sqm"].to_numpy()
    groups = comparable_groups(frame)
    strong_baseline, comparable_counts = comparable_baseline(test, groups, old_baseline)
    # Keep the established interval policy enabled. The price-adaptive
    # challenger is reported on the same holdout to expose its trade-offs.
    low, high = price_interval(predicted, absolute_policy)
    challenger_low, challenger_high = price_interval(predicted, relative_policy)
    overall = interval_metrics(truth, predicted, low, high)
    actual_price_groups = np.asarray(PRICE_BANDS)[predicted_price_bins(truth)]
    predicted_price_groups = np.asarray(PRICE_BANDS)[predicted_price_bins(predicted)]
    history_counts = np.array([
        maps[2].get(key, (0, 0))[1]
        for key in test[list(LEVELS)].itertuples(index=False, name=None)
    ])
    community_groups = np.asarray(COMMUNITY_HISTORY_STATES)[community_history_bins(history_counts)]
    slices = {
        "district": slice_metrics(truth, predicted, low, high, test["district"].to_numpy()),
        "actual_price_band": slice_metrics(truth, predicted, low, high, actual_price_groups),
        "predicted_price_band": slice_metrics(truth, predicted, low, high, predicted_price_groups),
        "community_history": slice_metrics(truth, predicted, low, high, community_groups),
    }
    challenger = interval_metrics(truth, predicted, challenger_low, challenger_high)
    location_policies, by_location = calibrate_location_levels(
        booster, city, maps, groups, calibration, test, absolute_policy,
    )
    by_location["community"] = {
        **overall, "comparable_baseline_mae_cny": round(float(mean_absolute_error(truth, strong_baseline)), 2),
    }
    metrics = {
        "rows_raw": raw_count, "rows_clean": len(frame),
        "reference_rows": len(reference), "train_rows": len(fit),
        "calibration_rows": len(calibration), "test_rows": len(test),
        "mae_cny": overall["mae_cny"],
        "baseline_mae_cny": round(float(mean_absolute_error(truth, old_baseline)), 2),
        "comparable_baseline_mae_cny": round(float(mean_absolute_error(truth, strong_baseline)), 2),
        "comparable_baseline_match_counts": comparable_counts,
        "r2": round(float(r2_score(truth, predicted)), 4),
        "coverage_pct": overall["coverage_pct"],
        "interval_width_cny": overall["median_width_cny"],
        "interval_method": absolute_policy["method"],
        "by_location": by_location,
        "interval_calibration_rows_by_predicted_price": relative_policy["calibration_rows"],
        "test_by_month": slice_metrics(truth, predicted, low, high, (test["sale_date"] // 100).to_numpy()),
        "slices": slices,
        "interval_comparison": {
            ABSOLUTE_INTERVAL_METHOD: {
                **overall,
                "by_actual_price": slices["actual_price_band"],
                "by_community_history": slices["community_history"],
            },
            RELATIVE_INTERVAL_METHOD: {
                **challenger,
                "by_actual_price": slice_metrics(truth, predicted, challenger_low, challenger_high, actual_price_groups),
                "by_community_history": slice_metrics(truth, predicted, challenger_low, challenger_high, community_groups),
            },
        },
    }
    # Save aggregates only. Raw transactions, source IDs and listing prices
    # are never serialized into the inference artifact.
    artifact = {
        "version": 3, "source": SOURCE, "metrics": metrics, "model": model,
        "location_policies": location_policies,
        "feature_names": FEATURES, "interval_policy": absolute_policy,
        "interval_offsets": absolute_policy["offsets"], "city_baseline": city, "geography": maps,
        "comparables": [group for group in groups if group["scope"] != "city"],
    }
    staged = args.output_dir / "model.joblib.tmp"
    joblib.dump(artifact, staged, compress=3)
    staged.replace(args.output_dir / "model.joblib")
    (args.output_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
