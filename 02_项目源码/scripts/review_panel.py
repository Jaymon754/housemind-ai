"""Render the small public subset of the frozen review for the Beijing workbench."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "frontend/src/data/review.json"


def build():
    def read(name):
        return json.loads((ROOT / "ml" / (name + "_v15.json")).read_bytes())
    questions, raw, report = read("questions"), read("predictions"), read("report")
    key = {q["id"]: q for q in read("challenge")["items"]}
    comparison = json.loads((ROOT / "ml/comparison_v18.json").read_bytes())
    from backend.app.agent.fact_check import check
    control = json.loads((ROOT / "ml/audit_v18.json").read_bytes())
    checks = []
    for row in control["trials"]:
        draft = control["control"].replace(row["original"], row["replacement"], 1)
        checks.append({"original": row["original"], "replacement": row["replacement"],
                       "verdict": row["audit"]["verdict"], "located": row["located"],
                       "issues": check(draft, control["evidence"])})
    summary = []
    for model, data in report["models"].items():
        summary.append({"name": model, "linked": data["linked"], "supported": data["supported"],
                        "abstained": data["abstained"], "unsupported": data["unsupported"],
                        "empty": data["outcomes"].get("empty_retrieval", 0), "requests": data["requests"],
                        "stable": sum(q["same_quotes"] and all(x == "quoted" for x in q["outcomes"])
                                      for q in data["per_question"]), "ms": data["median_ms"]})
    panel = []
    for q in questions:
        if not q["panel"]:
            continue
        row = key[q["id"]]
        trials = [{"name": t["model"], "round": t["round"], "quotes": t["quotes"], "status": t["status"]}
                  for t in raw["trials"] if t["id"] == q["id"]]
        panel.append({"id": q["id"], "question": q["question"], "fact": row["fact"],
                      "section": row.get("section"), "trials": trials})
    return {"audit": checks, "models": summary, "questions": panel, "retrieval": comparison["offline"]["retrieval"],
            "queries": comparison["offline"]["backend_counts"].get("chromadb", 0),
            "blocked": raw["blocked"], "negative": len(report["negative"]),
            "empty": sum(n["no_hit"] for n in report["negative"]),
            "cases": {name: row["reviews"] for name, row in read("agent")["steps"].items()}}


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(json.dumps(build(), ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf8")
