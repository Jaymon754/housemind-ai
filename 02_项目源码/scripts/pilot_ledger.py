"""Offline aggregation of manually reconciled delivered reports. No customer or order IDs in output."""
import argparse
import csv
from datetime import date
import json
from pathlib import Path
import re

HEADER = ["report_code", "cohort_code", "date", "received_fen", "refunded_fen",
          "model_fen", "review_fen", "other_fen", "reconciled"]


def summarize(rows):
    paid_days = {}
    totals = dict.fromkeys(HEADER[3:8], 0)
    unique = set()
    retained = 0
    for row in rows:
        if set(row) != set(HEADER) or row["reconciled"] != "yes":
            raise ValueError("仅接受列名完整且已人工核对的交付记录")
        for key in HEADER[:2]:
            if not re.fullmatch(r"[a-f0-9]{16}", row[key] or ""):
                raise ValueError("仅使用本地随机代号")
        code = row["report_code"]
        if code in unique:
            raise ValueError("报告代号重复，每份报告只留一行，退款更新原行")
        unique.add(code)
        day = date.fromisoformat(row["date"])
        if day > date.today() or day.isoformat() != row["date"]:
            raise ValueError("交付日期无效")
        for field in totals:
            if not re.fullmatch(r"[0-9]{1,10}", row[field] or ""):
                raise ValueError("请逐项录入实际成本及收退款，单位为分")
            totals[field] += int(row[field])
        net = int(row["received_fen"]) - int(row["refunded_fen"])
        if net < 0:
            raise ValueError("退款超过收款")
        if net:
            retained += 1
            paid_days.setdefault(row["cohort_code"], set()).add(day)
    if not unique:
        return {"状态": "没有交付记录，无法估计收入或成本"}
    costs = sum(totals[k] for k in HEADER[5:8])
    net = totals["received_fen"] - totals["refunded_fen"]
    return {"交付份数": len(unique), "净收款为正的份数": retained, "有净支付的试点代号数": len(paid_days),
            "不同日期再次净支付的代号数": sum(len(v) > 1 for v in paid_days.values()),
            "实收分": totals["received_fen"], "退款分": totals["refunded_fen"], "扣退款后分": net,
            "记录成本合计分": costs, "每份平均记录成本分": round(costs/len(unique), 2),
            "扣退款及已记录成本后分": net-costs,
            "口径": "仅限人工核账的交付台账，未独立验证凭证。代号不等于人数，未计入的成本会高估结余。"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--init", action="store_true", help="只创建空表头")
    args = parser.parse_args()
    if args.init:
        with args.file.open("x", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerow(HEADER)
    else:
        with args.file.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != HEADER:
                raise SystemExit("表头与模板不一致")
            print(json.dumps(summarize(reader), indent=2, ensure_ascii=False))
