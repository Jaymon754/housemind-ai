"""Compare Beijing retrieval by gold document and section, without paid calls."""
from __future__ import annotations

import json

from backend.app.rag.engine import get_rag_service

TRANSACTIONS = "19_beijing_transactions"
RENTAL = "20_beijing_rental"
COMPARABLES = (TRANSACTIONS, "历史样本与分组可比")
CALIBRATION = (TRANSACTIONS, "时间留出与 TreeSHAP")
RENT_SCOPE = (RENTAL, "整租、挂牌租金与面积换算")
RENT_YIELD = (RENTAL, "毛租金收益率")

# Each supported question has a hand-labelled source section. The unrelated
# queries also state Beijing, so a city-name match can't count as evidence.
GOLD = (
    ("二手住宅原始记录是哪几年的？", COMPARABLES),
    ("北京页面显示的是网上全部签约记录吗？", COMPARABLES),
    ("同种户型的成交太少时还会展示中位数吗？", COMPARABLES),
    ("可比小区的成交用了哪几个月？", COMPARABLES),
    ("历史估值的训练与最后检验采用哪些月份？", CALIBRATION),
    ("区间如何依据残差校准，最后用什么样本确认？", CALIBRATION),
    ("SHAP 贡献能解释户型对价格的因果关系吗？", CALIBRATION),
    ("模型显示的价格代表此刻的实际报价吗？", CALIBRATION),
    ("挂牌租金是机构签约租金还是面积参考？", RENT_SCOPE),
    ("面积换算出的月租能直接当作合同租金吗？", RENT_SCOPE),
    ("住建委转载的整租水平采取什么口径？", RENT_SCOPE),
    ("朝向、装修和费用承担为什么要核对？", RENT_SCOPE),
    ("毛收益率的分母用买房总价还是月租？", RENT_YIELD),
    ("空置和维修支出有计入毛租金收益率吗？", RENT_YIELD),
    ("能不能改用自己输入的月租计算毛回报？", RENT_YIELD),
    ("毛租赁收益是否能够判断贷款资格？", RENT_YIELD),
    ("北京明天会下雨吗？", None),
    ("北京故宫什么时候闭馆？", None),
    ("北京哪家烤鸭店营业到半夜？", None),
    ("给我一份北京飞伦敦的航班表。", None),
)


# Additional paraphrases, kept separate from the original development questions.
# Expected targets refer to an exact source AND section. Near-domain negatives
# deliberately mention housing topics that the four Beijing sections do not cover.
CHALLENGE = (
    ("一个小区只有四笔同类成交，页面会展示这个组的中位数吗？", COMPARABLES),
    ("小区成交记录不足，能查更大范围的同类成交吗？", COMPARABLES),
    ("可比成交统计按几居室和建筑面积分档吗？", COMPARABLES),
    ("测试月份的记录也拿来训练模型了吗？", CALIBRATION),
    ("区间的上下限取的是哪两个百分位？", CALIBRATION),
    ("房子的楼层贡献值能证明因果吗？", CALIBRATION),
    ("租约没签之前，能把全市挂牌均值当成这套房的租金吗？", RENT_SCOPE),
    ("整租调查和平台展示的单位面积租金出自同一家机构吗？", RENT_SCOPE),
    ("为什么两套同面积的房子还要看装修和费用由谁承担？", RENT_SCOPE),
    ("一年有两个月没租出去，毛收益率扣过空置损失吗？", RENT_YIELD),
    ("按月收的租金怎么折算成年化毛回报？", RENT_YIELD),
    ("房贷利息属于毛租金收益率已经减去的费用吗？", RENT_YIELD),
    ("北京二手住宅过户需要预约哪个窗口？", None),
    ("北京公租房轮候名单如何查询？", None),
    ("北京限行尾号是多少？", None),
    ("北京户口迁入的材料清单是什么？", None),
)


def evaluate(cases=GOLD) -> dict:
    rag = get_rag_service()
    supported = sum(expected is not None for _, expected in cases)
    unsupported = len(cases) - supported
    comparisons = {}
    misses = {}
    for strategy in ("bm25", "hybrid"):
        hit_at_1 = hit_at_3 = rejected = 0
        failures = []
        for question, expected in cases:
            results = rag.search(question, top_k=3, category="beijing", strategy=strategy)
            retrieved = [(result["doc_id"], result["section"]) for result in results]
            if expected is None:
                rejected += not results
                if results:
                    failures.append({"question": question, "expected": None, "retrieved": retrieved})
                continue
            hit_at_1 += bool(retrieved and retrieved[0] == expected)
            hit_at_3 += expected in retrieved
            if not retrieved or retrieved[0] != expected:
                failures.append({"question": question, "expected": expected, "retrieved": retrieved})
        comparisons[strategy] = {
            "hit_at_1": f"{hit_at_1}/{supported}",
            "hit_at_3": f"{hit_at_3}/{supported}",
            "out_of_scope_rejected": f"{rejected}/{unsupported}",
        }
        misses[strategy] = failures
    return {"cases": len(cases), "retrieval": comparisons, "top1_misses": misses}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--challenge", action="store_true", help="use additional paraphrases and near-domain negatives")
    print(json.dumps(evaluate(CHALLENGE if parser.parse_args().challenge else GOLD), ensure_ascii=False, indent=2))
