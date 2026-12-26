"""Aggregate voluntarily shared trial records offline. No identifiers in output."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median

KEY = ["否", "是", "否", "是"]


def answers(row, phase):
    if row["schema"] == "wangjing-v2" and row["order"][int(phase == "after")] == "B":
        return ["是", "否", "否", "是"]
    return KEY


def validate(row):
    if row.get("schema") not in ("wangjing-v1", "wangjing-v2") or not re.fullmatch("[0-9a-f]{24}", row["id"]):
        raise ValueError("无效试用记录")
    if row["schema"] == "wangjing-v2":
        if row.get("consent") is not True or row.get("order") not in ("AB", "BA"):
            raise ValueError("未同意匿名汇总或缺少题序")
    if type(row["prior"]) is not bool or type(row["readMs"]) is not int or row["readMs"] < 0:
        raise ValueError("阅读信息无效")
    if row["willingness"] not in ("未回答", "只用免费版", "1–5 元", "6–15 元", "16 元及以上"):
        raise ValueError("未知付费选项")
    if row["reuse"] not in ("未回答", "愿意", "不确定", "不会"):
        raise ValueError("未知再用选项")
    for phase in ("before", "after"):
        response = row[phase]
        items = response["choices"]
        if not isinstance(items, list) or len(items) != len(KEY) or any(x not in ("是", "否", "不确定") for x in items):
            raise ValueError("缺失判断")
        correct = sum(x == y for x, y in zip(items, answers(row, phase)))
        unsure = items.count("不确定")
        if any(type(response[k]) is not int for k in ("wrong", "unsure", "correct")):
            raise ValueError("无效分数")
        if (response["correct"], response["unsure"], response["wrong"]) != (correct, unsure, len(KEY)-correct-unsure):
            raise ValueError("答案与汇总不一致")
        if type(response["elapsedMs"]) is not int or response["elapsedMs"] < 0:
            raise ValueError("计时无效")


def summarize(rows):
    unique = {}
    for row in rows:
        validate(row)
        if unique.setdefault(row["id"], row) != row:
            raise ValueError("同一记录存在多个版本，请保留参与者确认的版本")
    cases = list(unique.values())
    if not cases:
        raise ValueError("没有可汇总的试用记录")
    if len({r["schema"] for r in cases}) != 1:
        raise ValueError("同题旧版与随机双卷须分开汇总")
    report = {"记录数": len(cases), "重复导出": len(rows)-len(cases), "开始时已有示例": sum(r["prior"] for r in cases),
              "阅读环节中位秒数含加载": median(r["readMs"] for r in cases)/1000}
    for phase, title in (("before", "前测"), ("after", "后测")):
        responses = [r[phase] for r in cases]
        report[title] = {
            "误判率%": round(100 * sum(x["wrong"] for x in responses)/(len(cases)*len(KEY)), 2),
            "不确定率%": round(100 * sum(x["unsure"] for x in responses)/(len(cases)*len(KEY)), 2),
            "各题正确记录数": [sum(r[phase]["choices"][i] == answers(r, phase)[i] for r in cases) for i in range(len(KEY))],
            "答题中位秒数": median(x["elapsedMs"] for x in responses)/1000,
        }
    report["答对题数变化"] = Counter("增加" if change > 0 else "减少" if change < 0 else "不变"
                                  for change in (r["after"]["correct"]-r["before"]["correct"] for r in cases))
    def paired(group):
        delta = [r["after"]["correct"] - r["before"]["correct"] for r in group]
        pairs = [(r["before"]["choices"][i], r["after"]["choices"][i], b, a)
                 for r in group for i, (b, a) in enumerate(zip(answers(r, "before"), answers(r, "after")))]
        return {"记录": len(group), "答对题数变化中位数": median(delta),
                "误判转正确": sum(x not in (b, "不确定") and y == a for x, y, b, a in pairs),
                "正确转误判": sum(x == b and y not in (a, "不确定") for x, y, b, a in pairs)}
    report["分题序配对"] = {order: paired([r for r in cases if r.get("order", "AA") == order])
                        for order in sorted({r.get("order", "AA") for r in cases})}
    report["每份付费意愿"] = Counter(r["willingness"] for r in cases)
    report["再次使用意愿"] = Counter(r["reuse"] for r in cases)
    report["说明"] = "题目难度、练习和自选参与可能影响结果。记录数无法证明独立人数，意愿不能当作实际购买或复用。"
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="仅放自愿提交的 wangjing-*.json 文件")
    parser.add_argument("--legacy", action="store_true", help="单独复查已获同意的旧版同题问卷")
    try:
        args = parser.parse_args()
        records = [json.loads(p.read_bytes()) for p in sorted(args.folder.glob("wangjing-*.json"))]
        schema = "wangjing-v1" if args.legacy else "wangjing-v2"
        if any(row.get("schema") != schema for row in records):
            raise ValueError("问卷版本不一致。旧版请分文件夹并使用 --legacy")
        result = summarize(records)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        parser.error(f"记录校验未通过 {exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
