"""Fields and provenance shared by Beijing training and inference."""
from pathlib import Path

import numpy as np
from xgboost import DMatrix

DATA_DIR = Path(__file__).resolve().parents[1] / "backend" / "data" / "beijing"
MODEL_PATH = DATA_DIR / "model.joblib"
SOURCE_COMMIT = "c0336894aced30e36ae23fb5473d004ab270ec3c"
SOURCE_SHA256 = "06dce8c21f6fa45abee5196d8fd2d61cbda1484326d2c323248eb1ed3558c968"
SOURCE_REPOSITORY = "https://github.com/muziyongshixin/beijing-housing-dashboard"
SOURCE_URL = f"https://raw.githubusercontent.com/muziyongshixin/beijing-housing-dashboard/{SOURCE_COMMIT}/docs/data/transactions.sqlite3"
SOURCE = {
    "label": "北京二手房成交分析看板 · 第三方历史成交样本",
    "url": f"{SOURCE_REPOSITORY}/tree/{SOURCE_COMMIT}",
    "start": "2018-04-04",
    "end": "2025-08-31",
    "sha256": SOURCE_SHA256,
}
RENT_METHOD_URL = "https://www.cih-index.com/data/index/rentIndex.html"
RENT_OFFICIAL_URL = "https://zjw.beijing.gov.cn/bjjs/zwgk46/ywtz/qt72/743957363/index.shtml"
RENT_REFERENCES = {
    "2025-07": (84.88, "https://www.cih-index.com/report/detail/105396.html"),
    "2025-08": (84.81, "https://www.cih-index.com/report/detail/107471.html"),
}
VALUATION_MONTHS = tuple(RENT_REFERENCES)
AREA_BINS = (20, 50, 70, 90, 110, 140, 180, 230, 301)
PRICE_BANDS = ("300 万以下", "300–550 万", "550 万及以上")
PRICE_CUTS = (3_000_000, 5_500_000)
COMMUNITY_HISTORY_STATES = ("无小区历史", "1–24 笔小区历史", "至少 25 笔小区历史")
ABSOLUTE_INTERVAL_METHOD = "absolute_residual"
RELATIVE_INTERVAL_METHOD = "log_residual_by_predicted_price"
FLOOR_NAMES = ("未知", "低楼层", "中楼层", "高楼层", "地下室")
ORIENTATION_NAMES = ("未知", "含南向", "无南向")
LABELS = {
    "area_sqm": "建筑面积",
    "rooms": "卧室数",
    "halls": "厅数",
    "floor_band": "楼层高低",
    "orientation": "朝向",
    "district_level": "行政区历史单价基准",
    "business_level": "商圈历史单价基准",
    "community_level": "小区历史单价基准",
}
FEATURES = list(LABELS)


def feature_array(values) -> np.ndarray:
    """Normalize the ordered feature contract before training or inference."""
    columns = getattr(values, "columns", None)
    if columns is not None and list(columns) != FEATURES:
        raise ValueError("北京模型输入的特征顺序与模型契约不一致。")
    array = np.asarray(values, dtype=np.float32)
    if array.ndim != 2 or array.shape[1] != len(FEATURES):
        raise ValueError("北京模型输入的特征数量与模型契约不一致。")
    return array


def feature_matrix(values, *, nthread: int = 1) -> DMatrix:
    return DMatrix(feature_array(values), feature_names=FEATURES, nthread=nthread)


def predicted_price_bins(prices):
    return np.searchsorted(PRICE_CUTS, prices, side="right")


def community_history_bins(counts):
    return np.searchsorted((1, 25), counts, side="right")


def price_interval(prices, policy: dict) -> tuple[np.ndarray, np.ndarray]:
    """Compute bounds under the same policy in holdout evaluation and inference."""
    points = np.asarray(prices, dtype=float)
    if policy["method"] == RELATIVE_INTERVAL_METHOD:
        index = predicted_price_bins(points)
        offsets = np.asarray(policy["offsets"], dtype=float)[index]
        low, high = points * np.exp(offsets.T)
    elif policy["method"] == ABSOLUTE_INTERVAL_METHOD:
        low_offset, high_offset = policy["offsets"]
        low, high = points + low_offset, points + high_offset
    else:
        raise ValueError("无法识别北京模型的区间校准方法。")
    return np.maximum(low, 0), high
