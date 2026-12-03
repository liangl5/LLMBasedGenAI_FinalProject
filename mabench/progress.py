"""Print what a results folder holds: finished and failed runs per system and budget, resolved counts, and spend.

    python -m mabench.progress results/final
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def progress(exp) -> dict:
    exp = Path(exp)
    done, failed = Counter(), Counter()
    for f in exp.glob("*/*/*/result.json"):
        done[f"{f.parts[-4]}__{f.parts[-3]}"] += 1
    for f in exp.glob("*/*/*/error.json"):
        if not f.with_name("result.json").exists():
            failed[f"{f.parts[-4]}__{f.parts[-3]}"] += 1
    resolved = {}
    if (exp / "resolved.json").exists():
        resolved = {k: len(v) for k, v in json.loads((exp / "resolved.json").read_text()).items()}
    spend = 0.0
    if (exp / "spend.jsonl").exists():
        spend = sum(json.loads(l)["usd"] for l in (exp / "spend.jsonl").read_text().splitlines() if l.strip())
    return {"done": dict(done), "failed": dict(failed), "resolved": resolved, "spend_usd": round(spend, 2)}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("exp", nargs="?", default="results/final")
    a = p.parse_args()
    r = progress(a.exp)
    labels = sorted(set(r["done"]) | set(r["failed"]))
    print(f"{'system__budget':<28}{'finished':>9}{'failed':>8}{'resolved':>10}")
    for label in labels:
        res = r["resolved"].get(label, "-")
        print(f"{label:<28}{r['done'].get(label, 0):>9}{r['failed'].get(label, 0):>8}{res!s:>10}")
    print(f"finished {sum(r['done'].values())}, failed {sum(r['failed'].values())}, spent ${r['spend_usd']:.2f}")
    if r["failed"]:
        print("failed runs are retried when you rerun the same phase command")


if __name__ == "__main__":
    main()
