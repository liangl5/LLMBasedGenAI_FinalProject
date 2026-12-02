"""RQ1: measure where a run lost budget and why it failed, from its trace, its patch, and the official test report.

Failure categories are assigned by fixed rules on objective evidence (see FAILURE_RULES), so the labels do not depend
on who reads the traces. A human spot-checks a sample; see docs/diagnosis.md.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path

import pandas as pd

from .sandbox import repo_path
from .tools import is_scratch

FILE_RX = re.compile(r"[\w./-]+\.py")
HISTORY_RX = re.compile(r"^\s*git\s+(log|show|blame)\b")

# Ordered: the first matching rule names the primary failure of an unresolved run.
FAILURE_RULES = [
    ("architect_used_budget", "team run where the Coder never started: the Architect alone exhausted the budget"),
    ("no_source_edit", "no source change was submitted before the run ended"),
    ("wrong_location", "the patch touches none of the files the reference fix changes"),
    ("incomplete_fix", "the patch touches some but not all reference files"),
    ("regression", "the patch breaks tests that passed before (PASS_TO_PASS failures)"),
    ("wrong_fix", "right files, no regressions, but the target tests still fail"),
    ("unscored", "no official test report was found for this run"),
]


def is_source(path) -> bool:
    """A file that counts toward the submitted patch: not scratch, not the repository's tests/ directory."""
    try:
        p = repo_path(str(path or ""))
    except ValueError:
        return False
    return p not in ("", ".") and not is_scratch(p) and p != "tests" and not p.startswith("tests/")


def patch_files(patch: str) -> list:
    return sorted(set(re.findall(r"^diff --git a/(\S+) b/", patch or "", re.M)))


def trace_metrics(events: list, gold_files=()) -> dict:
    gold = set(gold_files)
    seen, repeated_reads, repeated_searches, cross_role = {}, 0, 0, 0
    contexts, handoff_chars, failed_tests, architect_files, coder_files = [], 0, 0, set(), set()
    used, roles, history_cmds, tester_passed = 0, set(), 0, False
    first_source_edit = first_gold_edit = None
    last_handoff, last_role, coder_inputs = "", None, []
    forced = {"architect": 0, "coder": 0, "tester": 0}
    wrap_ups = escalations = passed_rejected = edit_nudges = tester_skipped = lock_refusals = 0
    verdict_nudges = verdict_refusals = 0
    snapshots, coder_turn_edits, anchor_files = [], [], set()
    architect_reads, coder_reads, coder_rereads = set(), 0, 0
    for e in events:
        kind, role = e["kind"], e["role"]
        if kind == "llm_request":
            contexts.append(e["context_chars"])
            roles.add(role)
            if role == "coder" and last_role != "coder":
                coder_inputs.append(last_handoff)   # what this Coder turn was handed
                coder_turn_edits.append(set())
            last_role = role
        elif kind == "llm_response":
            used = e.get("used", used)
        elif kind == "forced_handoff":
            forced[role] = forced.get(role, 0) + 1
        elif kind == "wrap_up":
            wrap_ups += 1
        elif kind == "escalate":
            escalations += 1
        elif kind == "passed_rejected":
            passed_rejected += 1
        elif kind == "edit_nudge":
            edit_nudges += 1
        elif kind == "edit_lock_refused":
            lock_refusals += 1
        elif kind == "verdict_nudge":
            verdict_nudges += 1
        elif kind == "verdict_lock_refused":
            verdict_refusals += 1
        elif kind == "tester_skipped":
            tester_skipped += 1
        elif kind == "patch_snapshot":
            snapshots.append(e["digest"])
        elif kind == "anchors":
            anchor_files |= {a["file"] for a in e.get("anchors", [])}
        elif kind == "handoff":
            handoff_chars += e["chars"]
            last_handoff = e["content"]
            if role == "architect":
                architect_files |= set(FILE_RX.findall(e["content"]))
        elif kind == "finish" and role == "tester":
            failed_tests += not e["passed"]
            tester_passed |= bool(e["passed"])
        elif kind == "tool":
            args = e["args"]
            path = args.get("path")
            if e["tool"] == "read_file" and e["ok"]:
                if role == "architect":
                    architect_reads.add(path)
                elif role == "coder":
                    coder_reads += 1
                    coder_rereads += path in architect_reads
            if e["tool"] == "edit_file" and e["ok"] and is_source(path):
                if role == "coder":
                    coder_files.add(path)
                    if coder_turn_edits:
                        coder_turn_edits[-1].add(repo_path(path))
                first_source_edit = used if first_source_edit is None else first_source_edit
                if path in gold and first_gold_edit is None:
                    first_gold_edit = used
            if e["tool"] == "run_command" and HISTORY_RX.match(args.get("command", "")):
                history_cmds += 1
            if e["tool"] in ("read_file", "search"):
                key = (e["tool"], path, args.get("pattern"), args.get("start_line"))
                if key in seen:
                    repeated_reads += e["tool"] == "read_file"
                    repeated_searches += e["tool"] == "search"
                    cross_role += role not in seen[key]
                    seen[key].add(role)
                else:
                    seen[key] = {role}
    team = "architect" in roles
    planned = {repo_path(f) for f in architect_files | anchor_files if is_source(f)}
    edit_turns = [t for t in coder_turn_edits if t]
    empty_digest = hashlib.sha1(b"").hexdigest()[:12]
    # A hypothesis is "lost" when the Architect named files and the Coder edited none of them.
    lost = bool(architect_files and coder_files and not architect_files & coder_files)
    # Retained when the last Coder turn was handed text that still names a file the Architect named.
    retained = None
    if team and architect_files and coder_inputs:
        retained = bool(architect_files & set(FILE_RX.findall(coder_inputs[-1])))
    return {"repeated_reads": repeated_reads, "repeated_searches": repeated_searches,
            "cross_role_repeats": cross_role, "max_context_chars": max(contexts, default=0),
            "handoff_chars": handoff_chars, "failed_test_rounds": failed_tests, "hypothesis_lost": lost,
            "history_commands": history_cmds, "coder_reached": "coder" in roles if team else None,
            "tester_reached": "tester" in roles if team else None, "tester_passed": tester_passed if team else None,
            "root_cause_retained": retained, "coder_turns": len(coder_inputs) if team else None,
            "tokens_to_first_source_edit": first_source_edit, "tokens_to_first_gold_edit": first_gold_edit,
            "wrap_ups": wrap_ups, "forced_architect": forced["architect"], "forced_coder": forced["coder"],
            "forced_tester": forced["tester"],
            # Futile loops: a Tester round that saw the same patch as the round before (the Coder changed nothing).
            "tester_rounds": len(snapshots),
            "unchanged_patch_rounds": sum(a == b for a, b in zip(snapshots, snapshots[1:])),
            "empty_patch_rounds": sum(d == empty_digest for d in snapshots),
            "escalations": escalations, "passed_rejected": passed_rejected,
            "edit_nudges": edit_nudges, "lock_refusals": lock_refusals,
            "verdict_nudges": verdict_nudges, "verdict_refusals": verdict_refusals, "tester_skipped": tester_skipped,
            # Coder turns whose source edits touch none of the files the Architect named or anchored.
            "coder_turns_off_plan": sum(not (t & planned) for t in edit_turns) if planned else None,
            "coder_reads": coder_reads if team else None,
            "coder_reread_share": round(coder_rereads / coder_reads, 3) if team and coder_reads else None,
            "anchor_files": sorted(anchor_files)}


def test_report(exp: Path, system: str, budget, instance_id: str):
    label = f"{system}__{budget}"
    path = exp / "logs" / "run_evaluation" / f"mabench_{label}" / label / instance_id / "report.json"
    if not path.exists():
        return None
    return json.loads(path.read_text()).get(instance_id)


def failure_label(row: dict) -> str | None:
    """Primary failure of an unresolved run, by the first matching rule in FAILURE_RULES."""
    if row.get("resolved"):
        return None
    if row.get("coder_reached") is False:
        return "architect_used_budget"
    if not row["patch_files"]:
        return "no_source_edit"
    if row["localization_hit"] is False:
        return "wrong_location"
    if row["localization_recall"] is not None and row["localization_recall"] < 1:
        return "incomplete_fix"
    if row.get("p2p_failures") is None:
        return "unscored"
    if row["p2p_failures"] > 0:
        return "regression"
    return "wrong_fix"


def collect(exp, manifest="data/manifest.json") -> pd.DataFrame:
    exp = Path(exp)
    gold = {}
    if Path(manifest).exists():
        for split in json.loads(Path(manifest).read_text()).values():
            gold.update({i["instance_id"]: i.get("gold_files", []) for i in split})
    resolved_path = exp / "resolved.json"
    resolved = {k: set(v) for k, v in json.loads(resolved_path.read_text()).items()} if resolved_path.exists() else None
    rows = []
    for f in sorted(exp.glob("*/*/*/result.json")):
        r = json.loads(f.read_text())
        iid, g = r["instance_id"], gold.get(r["instance_id"], [])
        trace = [json.loads(l) for l in f.with_name("trace.jsonl").read_text(encoding="utf-8").splitlines()]
        files = patch_files(r["patch"])
        hit = bool(set(files) & set(g)) if g and files else (False if g else None)
        row = {"system": r["system"], "budget": r["budget"], "instance_id": iid, "category": r.get("category"),
               "stop": r["stop"], "tokens": r["tokens"], "llm_calls": r.get("llm_calls"),
               "cached_share": round(r.get("cached_tokens", 0) / max(r.get("input_tokens", 1), 1), 3),
               "fix_loops": r.get("fix_loops", 0), "patch_files": files, "gold_files": g,
               "localization_hit": hit,
               "localization_recall": round(len(set(files) & set(g)) / len(g), 3) if g else None,
               **{f"tokens_{k}": v for k, v in (r.get("by_role") or {}).items()},
               **trace_metrics(trace, g)}
        row["anchor_gold_hit"] = bool(set(row["anchor_files"]) & set(g)) if row["anchor_files"] and g else None
        if resolved is not None:
            row["resolved"] = iid in resolved.get(f"{r['system']}__{r['budget']}", set())
            row["claimed_done_unresolved"] = r["stop"] == "finished" and not row["resolved"]
            if row["tester_passed"] is not None:
                row["tester_false_pass"] = row["tester_passed"] and not row["resolved"]
                # The Tester never accepted a patch that the official tests accept (includes rejected passes).
                row["tester_false_fail"] = bool(row["tester_reached"]) and not row["tester_passed"] and row["resolved"]
        report = test_report(exp, r["system"], r["budget"], iid)
        if report:
            status = report.get("tests_status", {})
            row["f2p_failures"] = len(status.get("FAIL_TO_PASS", {}).get("failure", []))
            row["p2p_failures"] = len(status.get("PASS_TO_PASS", {}).get("failure", []))
        row["failure"] = failure_label(row) if resolved is not None else None
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exp")
    p.add_argument("--manifest", default="data/manifest.json")
    a = p.parse_args()
    df = collect(a.exp, a.manifest)
    if df.empty:
        raise SystemExit(f"no finished runs under {a.exp}")
    out = Path(a.exp) / "diagnosis.csv"
    df.to_csv(out, index=False)
    numeric = df.select_dtypes(["number", "bool"]).drop(columns="budget")
    print(numeric.groupby([df.system, df.budget]).mean().round(2).T.to_string())
    if "failure" in df and df["failure"].notna().any():
        print("\nPrimary failure of unresolved runs:")
        print(pd.crosstab(df["failure"], df["system"]).to_string())
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
