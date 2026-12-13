"""The compared systems as LangGraph graphs. Only coordination differs between them."""
import hashlib
import json
import re
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .agent import EDIT_LOCKED, EDIT_NOW, NOOP_EDIT, VERDICT_LOCKED, VERDICT_NOW, WRAP_UP, Context, run_agent
from .budget import BudgetExceeded
from .provenance import provenance
from .sandbox import SCRATCH, repo_path
from .tools import is_evidence, is_scratch, truncate

_PATCH_FILE = re.compile(r"^diff --git a/(\S+) b/", re.M)
HANDOFF_KEYS = ("root_cause", "relevant_files", "tests_run", "observed_failures")
# Shared by every system: environment facts.
COMMON = ("You are working in a Python repository to fix the reported issue. Use the tools. Call finish when done."
          " In the Django repository, run tests from the repository root with"
          " ./tests/runtests.py --settings=test_sqlite --parallel 1 <test labels>,"
          " for example ./tests/runtests.py --settings=test_sqlite --parallel 1 forms_tests.tests.test_forms."
          " Do not use pytest for Django.")

# Single agent: unchanged since the 2026-12-02 pilot (prompt version ae749257), so those runs stay valid.
BASE = (COMMON +
        f" Put throwaway files such as bug reproduction scripts and any new tests under {SCRATCH}/; files there and"
        " changes under tests/ are never part of the submitted patch, so fix the bug in the source code."
        " Work economically, because every token you read or write counts against a fixed budget: search before"
        " reading, read only the lines you need, do not re-read files you have already seen, and edit the source as"
        " soon as you understand the cause, then run the most relevant tests.")
SINGLE = BASE + " Locate the cause, edit the source, verify with tests, then finish."

# Team roles: the same facts and economy advice, with each role told what ends its turn. The 2026-12-02 pilot gave
# every role the single agent's "edit the source as soon as you understand the cause" line, which contradicted the
# Architect's and Tester's "do not edit source files" and left the Architect with no reachable end to its turn.
TEAM_BASE = (COMMON +
             f" Put throwaway files such as bug reproduction scripts and any new tests under {SCRATCH}/; files there"
             " and changes under tests/ are never part of the submitted patch."
             " Work economically, because every token any team member reads or writes counts against one fixed budget"
             " that the whole team shares: search before reading, read only the lines you need, and do not re-read"
             " files you have already seen.")
ARCHITECT = (TEAM_BASE + " You are the Architect: find the root cause and a concrete fix plan (which file, which"
             f" function, what to change). Do not edit source files; you may only write files under {SCRATCH}/, for"
             " example a short script that reproduces the bug. Your turn ends with a handoff: as soon as the root cause"
             " is well supported, call finish with it and the fix plan. The Coder and the Tester work after you on the"
             " same budget, so do not implement or fully verify the fix yourself.")
CODER = (TEAM_BASE + " You are the Coder: implement the fix in the source code as soon as you understand the plan,"
         " then run the most relevant tests. Do not modify tests. Call finish with a short summary of your change.")
TESTER = (TEAM_BASE + " You are the Tester: check whether the fix works by running the most relevant tests and, where"
          f" useful, a reproduction script under {SCRATCH}/. Do not edit source files; you may only write files under"
          f" {SCRATCH}/. Call finish with passed=true only if the fix works.")
STRUCTURED = (" The finish summary must be a JSON object with keys root_cause (string), relevant_files (list), "
              "tests_run (list), and observed_failures (list).")

# Task framing shared by every team system.
ISSUE_HEADER = "Issue:\n"
HANDOFF_HEADER = "Handoff from previous agent:\n"
RECORD_HEADER = "Completed work so far:\n"

# Improvement A: a persistent case file owned by the framework.
CASE_ALL = (" A shared case file in your task records the current root cause, files already inspected, and every"
            " previous fix attempt with its test output. Trust it, and avoid re-reading files unless you need details.")
CASE_ARCHITECT = (' Finish with a JSON object: {"root_cause": string, "relevant_files": [paths],'
                  ' "findings": [{"file": path, "note": string}]}. Your root cause is kept for every later agent.')
# Improvement A+: code anchors. The framework copies the anchored lines into every later task.
CASE_ANCHORS = (' Also include "anchors": up to 3 objects {"file": path, "start_line": int, "end_line": int}, each'
                " marking code the Coder must change; the framework copies those lines into the case file for the"
                " Coder.")
ANCHORS_ALL = (" Code excerpts below the case file are copied from the repository at the start of your turn, with"
               " line numbers; use them instead of reading those lines again.")
EXCERPTS_HEADER = "=== Code excerpts (current repository) ==="

# Improvement B: verified tests and escalation back to the Architect.
ESCALATE_TESTER = (" passed=true is accepted only with evidence: your last run of the most relevant tests or of a"
                   f" reproduction script under {SCRATCH}/ must exit with code 0. Where the existing tests do not cover"
                   " the issue, write a reproduction script that exits non-zero while the bug is present and 0 once it is"
                   " fixed.")
NO_PATCH = ("The previous Coder turn changed no source file, so there was nothing to test. Implement the fix in the source"
            " code now.")
REDIAGNOSE = ("Fix attempts based on the current root cause failed repeatedly. Re-examine the issue and the recorded"
              " failures. Keep the root cause only if you still believe it; otherwise replace it with a better one.")


def prompts_for(cfg) -> dict:
    """Exactly the prompt texts a system can show the model, so prompt_version changes only when they do."""
    if cfg.system == "single":
        return {"single": SINGLE, "issue": ISSUE_HEADER}
    f = cfg.flags
    out = {"architect": ARCHITECT, "coder": CODER, "tester": TESTER, "issue": ISSUE_HEADER, "handoff": HANDOFF_HEADER}
    if f.structured_handoff:
        out["structured"] = STRUCTURED
    if f.shared_record:
        out["record"] = RECORD_HEADER
    if f.case_file:
        out.update(case_all=CASE_ALL, case_architect=CASE_ARCHITECT)
    if f.code_anchors:
        out.update(case_anchors=CASE_ANCHORS, anchors_all=ANCHORS_ALL, excerpts=EXCERPTS_HEADER,
                   anchor_limits=repr((cfg.max_anchors, cfg.anchor_lines, cfg.anchor_chars)))
    if f.escalate:
        out.update(escalate_tester=ESCALATE_TESTER, rediagnose=REDIAGNOSE, no_patch=NO_PATCH, verdict_now=VERDICT_NOW,
                   verdict_locked=VERDICT_LOCKED, verdict_lock_share=repr(cfg.verdict_lock_share))
    if f.edit_checkpoint:
        out.update(edit_now=EDIT_NOW, edit_locked=EDIT_LOCKED, noop_edit=NOOP_EDIT,
                   edit_checkpoint_share=repr(cfg.edit_checkpoint_share))
    if f.role_budget:
        out.update(wrap_up=WRAP_UP, shares=repr(cfg.role_shares))
    return out


# Roles that may still act after each role, used to split the remaining budget (the Tester can send work back).
FOLLOWERS = {"architect": ("coder", "tester"), "coder": ("tester",), "tester": ("coder",)}


def turn_allowance(cfg, role: str, remaining: int) -> int:
    """Handoff improvement: this turn's share of what is left, so unused tokens flow to the roles after it."""
    shares = dict(cfg.role_shares)
    mine = shares[role]
    return int(remaining * mine / (mine + sum(shares[f] for f in FOLLOWERS[role])))


class TeamState(TypedDict, total=False):
    issue: str
    handoff: str
    record: list
    case: dict
    fix_loops: int
    failed_since_diagnosis: int
    rediagnoses: int
    next: str
    passed: bool
    stop: str


def _json_object(text: str):
    body = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def parse_handoff(text: str) -> dict:
    """Keep the schema fields; a malformed reply survives as notes instead of being lost."""
    data = _json_object(text)
    if data is None:
        return {"notes": text}
    return {k: data[k] for k in HANDOFF_KEYS if k in data} or {"notes": text}


# ---- Improvement A: case file -------------------------------------------------------------------

def new_case() -> dict:
    return {"root_cause": "", "rejected_root_causes": [], "inspected": {}, "attempts": [], "anchors": []}


def _anchor_file(path) -> str | None:
    """A repository source file an anchor may point to (not scratch, not tests/), normalized."""
    try:
        p = repo_path(str(path or ""))
    except ValueError:
        return None
    if p in ("", ".") or is_scratch(p) or p == "tests" or p.startswith("tests/"):
        return None
    return p


def _as_line(value) -> int | None:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n >= 1 else None


def parse_anchors(raw, max_anchors: int, max_lines: int) -> list:
    """Anchors the Architect named, cleaned: source files only, at most `max_lines` lines each, no duplicates."""
    out = []
    for a in raw if isinstance(raw, list) else []:
        if not isinstance(a, dict):
            continue
        path, start = _anchor_file(a.get("file")), _as_line(a.get("start_line"))
        if path is None or start is None:
            continue
        end = _as_line(a.get("end_line")) or start
        end = min(max(end, start), start + max_lines - 1)
        anchor = {"file": path, "start_line": start, "end_line": end, "source": "architect"}
        if all((x["file"], x["start_line"]) != (path, start) for x in out):
            out.append(anchor)
        if len(out) == max_anchors:
            break
    return out


def anchors_from_reads(read_ranges, max_anchors: int, max_lines: int) -> list:
    """Fallback when the Architect named no anchors (e.g. a forced handoff): its last distinct source reads."""
    out = []
    for path, start in reversed(list(read_ranges or [])):
        path, start = _anchor_file(path), _as_line(start) or 1
        if path is None or any((x["file"], x["start_line"]) == (path, start) for x in out):
            continue
        out.append({"file": path, "start_line": start, "end_line": start + max_lines - 1, "source": "reads"})
        if len(out) == max_anchors:
            break
    return out[::-1]


def record_architect(case: dict, summary: str, reads: list, read_ranges=(), anchor_limits=None) -> dict:
    """Only the Architect sets the root cause; an empty or unusable reply never erases the current one.

    `anchor_limits` = (max_anchors, max_lines) turns on A+: the anchors are replaced on every Architect turn, by the
    ones it named or, if it named none, by its last reads.
    """
    case = json.loads(json.dumps(case))
    case.setdefault("anchors", [])
    parsed = _json_object(summary)
    data = parsed or {}
    if anchor_limits:
        named = parse_anchors(data.get("anchors"), *anchor_limits)
        fallback = anchors_from_reads(read_ranges, *anchor_limits)
        case["anchors"] = named or fallback or case["anchors"]
    root = str(data.get("root_cause") or "" if parsed is not None else summary).strip()
    if root and root != case["root_cause"]:
        if case["root_cause"]:
            case["rejected_root_causes"].append(case["root_cause"])
        case["root_cause"] = truncate(root, 1500)
    for path in reads:
        case["inspected"].setdefault(str(path), "")
    for f in data.get("findings") or []:
        if isinstance(f, dict) and f.get("file"):
            case["inspected"][str(f["file"])] = truncate(str(f.get("note", "")), 200)
    for path in data.get("relevant_files") or []:
        case["inspected"].setdefault(str(path), "")
    return case


def record_coder(case: dict, summary: str, edited: list, reads: list) -> dict:
    case = json.loads(json.dumps(case))
    for path in reads:
        case["inspected"].setdefault(str(path), "")
    case["attempts"].append({"round": len(case["attempts"]) + 1, "edited": sorted(set(map(str, edited))),
                             "coder_note": truncate(summary, 500), "tests": [], "verdict": "untested"})
    return case


def record_tester(case: dict, summary: str, command_results: list, verdict: str) -> dict:
    case = json.loads(json.dumps(case))
    if not case["attempts"]:
        case["attempts"].append({"round": 1, "edited": [], "coder_note": "", "tests": [], "verdict": "untested"})
    last = case["attempts"][-1]
    last["tests"] = [{"command": truncate(c["command"], 200), "exit": c["exit"], "tail": c["tail"]}
                     for c in command_results[-3:]]
    last["tester_note"] = truncate(summary, 500)
    last["verdict"] = verdict
    return case


def _attempt_lines(a: dict, detailed: bool) -> list:
    head = f"Attempt {a['round']}: edited {a['edited'] or 'nothing'}; verdict {a['verdict']}"
    if not detailed:
        return [head]
    lines = [head]
    if a.get("coder_note"):
        lines.append(f"  Coder: {truncate(a['coder_note'], 300)}")
    for t in a.get("tests", []):
        lines.append(f"  $ {t['command']}  -> exit {t['exit']}")
        if t["tail"]:
            lines.append("    " + t["tail"][-800:].replace("\n", "\n    "))
    if a.get("tester_note"):
        lines.append(f"  Tester: {truncate(a['tester_note'], 300)}")
    return lines


def render_case(case: dict, limit: int) -> str:
    """Priority when space runs out: root cause, then the latest attempt, then older attempts, then file lists."""
    head = ["=== Case file ===", f"Root cause (Architect): {case['root_cause'] or 'not established yet'}"]
    if case["rejected_root_causes"]:
        head.append("Rejected root causes: " + " | ".join(truncate(r, 200) for r in case["rejected_root_causes"]))
    files = list(case["inspected"].items())
    if files:
        head.append("Files inspected: " + "; ".join(f"{p} ({n})" if n else p for p, n in files[:30]))
    attempts = case["attempts"]
    blocks = [_attempt_lines(a, i >= len(attempts) - 2) for i, a in enumerate(attempts)]
    omitted = 0

    def build():
        note = [f"({omitted} earlier attempts omitted)"] if omitted else []
        return "\n".join(head + note + [line for b in blocks for line in b])

    text = build()
    while len(text) > limit and len(blocks) > 2:
        blocks.pop(0)
        omitted += 1
        text = build()
    if len(text) > limit and len(blocks) == 2:
        blocks[0] = _attempt_lines(attempts[-2], False)
        text = build()
    if len(text) > limit and files:
        head[-1] = "Files inspected: " + "; ".join(p for p, _ in files[:30])
        text = build()
    return text[:limit]  # the root cause sits at the top, so a hard cut never removes it


def render_excerpts(anchors: list, sandbox, limit: int) -> str:
    """A+: the anchored lines as they are in the repository now, numbered like read_file output."""
    if not anchors:
        return ""
    share = max(limit // len(anchors), 200)
    parts = [EXCERPTS_HEADER]
    for a in anchors:
        try:
            lines = sandbox.read(a["file"]).splitlines()
        except Exception:  # deleted or unreadable: say so rather than fail the run
            parts.append(f"--- {a['file']} (not readable now) ---")
            continue
        end = min(a["end_line"], len(lines))
        body = "\n".join(f"{n}: {lines[n - 1]}" for n in range(a["start_line"], end + 1))
        parts.append(truncate(f"--- {a['file']} lines {a['start_line']}-{end} of {len(lines)} ---\n{body}", share))
    return "\n".join(parts)[:limit]


def patch_digest(patch: str) -> str:
    return hashlib.sha1((patch or "").encode()).hexdigest()[:12]


# ---- Improvement B: verified pass ---------------------------------------------------------------

def verified_pass(command_results: list) -> bool:
    """passed=true counts only if the Tester's last test run or reproduction-script run exited 0.

    pilot4 required a reproduction script and so rejected three correct patches whose tests the Tester had run."""
    runs = [c for c in command_results if is_evidence(c["command"])]
    return bool(runs) and runs[-1]["exit"] == 0


# ---- graphs -------------------------------------------------------------------------------------

def _guarded(fn):
    def node(state):
        try:
            return fn(state)
        except BudgetExceeded as e:
            return {"stop": e.reason}
    return node


def _single_graph(ctx):
    def agent(state):
        run_agent(ctx, "single", SINGLE, ISSUE_HEADER + state["issue"], use_compaction=True)
        return {"stop": "finished"}

    g = StateGraph(TeamState)
    g.add_node("agent", _guarded(agent))
    g.add_edge(START, "agent")
    g.add_edge("agent", END)
    return g.compile()


def _team_graph(ctx):
    cfg, flags = ctx.cfg, ctx.cfg.flags
    suffix = STRUCTURED if flags.structured_handoff else ""
    if flags.case_file:
        suffix += CASE_ALL
    if flags.code_anchors:
        suffix += ANCHORS_ALL

    def task(state, extra=""):
        parts = [ISSUE_HEADER + state["issue"]]
        if flags.case_file:
            parts.append(render_case(state.get("case") or new_case(), cfg.case_file_chars))
        if flags.code_anchors:
            excerpts = render_excerpts((state.get("case") or {}).get("anchors", []), ctx.sandbox, cfg.anchor_chars)
            if excerpts:
                parts.append(excerpts)
        if state.get("handoff"):
            parts.append(HANDOFF_HEADER + state["handoff"])
        if flags.shared_record and state.get("record"):
            parts.append(RECORD_HEADER + "\n".join(state["record"]))
        if extra:
            parts.append(extra)
        return "\n\n".join(parts)

    def step(state, role, system, extra="", before=None):
        if before is None and role in ("architect", "tester"):
            before = ctx.sandbox.diff()
        if role == "tester":  # diagnosis only: lets us see rounds in which the Coder changed nothing
            ctx.trace.emit("patch_snapshot", role, chars=len(before), digest=patch_digest(before),
                           files=sorted(set(_PATCH_FILE.findall(before))))
        limit = edit_by = None
        if flags.role_budget:
            limit = turn_allowance(cfg, role, ctx.ledger.remaining)
            ctx.trace.emit("role_share", role, allowance=limit, remaining=ctx.ledger.remaining)
        verdict_by = None
        if flags.edit_checkpoint and role == "coder":
            edit_by = int((limit or ctx.ledger.remaining) * cfg.edit_checkpoint_share)
        if flags.escalate and role == "tester":
            verdict_by = int((limit or ctx.ledger.remaining) * cfg.verdict_lock_share)
        anchored = [a["file"] for a in (state.get("case") or {}).get("anchors", [])] if edit_by is not None else []
        r = run_agent(ctx, role, system + suffix, task(state, extra), turn_limit=limit, edit_by=edit_by,
                      edit_files=anchored, verdict_by=verdict_by)
        if before is not None and ctx.sandbox.diff() != before:  # source changed through run_command
            ctx.trace.emit("role_violation", role, via="run_command")
        handoff = json.dumps(parse_handoff(r.summary)) if flags.structured_handoff else r.summary
        ctx.trace.emit("handoff", role, chars=len(handoff), content=handoff[:2000])
        entry = f"{role}: edited {sorted(set(r.edited)) or 'nothing'}; ran {r.commands[-5:] or 'nothing'}"
        return r, {"handoff": handoff, "record": state.get("record", []) + [entry]}

    def save_case(update, role, case):
        update["case"] = case
        ctx.trace.emit("case_file", role, root_cause=truncate(case["root_cause"], 500),
                       attempts=len(case["attempts"]), inspected=len(case["inspected"]),
                       rejected=len(case["rejected_root_causes"]))

    def architect(state):
        again = state.get("rediagnoses", 0) > 0 and state.get("failed_since_diagnosis", 0) == 0
        system = ARCHITECT + (CASE_ARCHITECT if flags.case_file else "") + (CASE_ANCHORS if flags.code_anchors else "")
        r, update = step(state, "architect", system, REDIAGNOSE if again else "")
        if flags.case_file:
            limits = (cfg.max_anchors, cfg.anchor_lines) if flags.code_anchors else None
            case = record_architect(state.get("case") or new_case(), r.summary, r.reads, r.read_ranges, limits)
            save_case(update, "architect", case)
            if flags.code_anchors:
                ctx.trace.emit("anchors", "architect", anchors=case["anchors"],
                               source=sorted({a["source"] for a in case["anchors"]}))
        return update

    def coder(state):
        r, update = step(state, "coder", CODER)
        if flags.case_file:
            save_case(update, "coder", record_coder(state.get("case") or new_case(), r.summary, r.edited, r.reads))
        return update

    def tester(state):
        patch = ctx.sandbox.diff()
        if flags.escalate and not patch:
            # B: nothing to test. Counts as a failed round (so repeated empty rounds escalate) without a Tester turn.
            ctx.trace.emit("tester_skipped", "tester", reason="empty patch")
            update = {"handoff": NO_PATCH, "record": state.get("record", []) + ["tester: skipped, no source change"]}
            if flags.case_file:
                save_case(update, "tester", record_tester(state.get("case") or new_case(), NO_PATCH, [], "no_change"))
            return _after_failed_round(state, update)
        system = TESTER + (ESCALATE_TESTER if flags.escalate else "")
        r, update = step(state, "tester", system, before=patch)
        passed = r.passed
        if passed and flags.escalate and not verified_pass(r.command_results):
            passed = False
            ctx.trace.emit("passed_rejected", "tester", reason="no passing test or reproduction run")
        if flags.case_file:
            verdict = "passed" if passed else ("passed_rejected" if r.passed else "failed")
            save_case(update, "tester", record_tester(state.get("case") or new_case(), r.summary,
                                                      r.command_results, verdict))
        if passed:
            return {**update, "passed": True, "stop": "finished"}
        return _after_failed_round(state, update)

    def _after_failed_round(state, update):
        loops = state.get("fix_loops", 0) + 1
        failed = state.get("failed_since_diagnosis", 0) + 1
        update.update(fix_loops=loops, failed_since_diagnosis=failed, next="coder")
        if flags.escalate and failed >= cfg.escalate_after:
            if state.get("rediagnoses", 0) < cfg.max_rediagnoses:
                update.update(next="architect", failed_since_diagnosis=0, rediagnoses=state.get("rediagnoses", 0) + 1)
                ctx.trace.emit("escalate", "tester", after_failures=failed, rediagnosis=update["rediagnoses"])
            else:
                update["stop"] = "escalation_exhausted"
        elif flags.fix_loop_limit and loops >= cfg.max_fix_loops:
            update["stop"] = "fix_loop_limit"
        return update

    def go_on(next_node):
        return lambda state: END if state.get("stop") else next_node

    def after_tester(state):
        return END if state.get("stop") else state.get("next", "coder")

    g = StateGraph(TeamState)
    for name, fn in (("architect", architect), ("coder", coder), ("tester", tester)):
        g.add_node(name, _guarded(fn))
    g.add_edge(START, "architect")
    g.add_conditional_edges("architect", go_on("coder"), ["coder", END])
    g.add_conditional_edges("coder", go_on("tester"), ["tester", END])
    g.add_conditional_edges("tester", after_tester, ["coder", "architect", END])
    return g.compile()


def run_system(cfg, issue: dict, llm, sandbox, trace, ledger) -> dict:
    ctx = Context(cfg, llm, sandbox, ledger, trace)
    graph = _single_graph(ctx) if cfg.system == "single" else _team_graph(ctx)
    started, origin = time.time(), provenance(cfg)
    trace.emit("start", "system", system=cfg.system, instance_id=issue["instance_id"], budget=cfg.token_budget,
               prompt_version=origin["prompt_version"], git_commit=origin["git_commit"])
    state = graph.invoke({"issue": issue["problem_statement"]},
                         {"recursion_limit": cfg.max_steps * 3 + 10})
    patch = sandbox.diff()  # always collected, so a budget stop still submits partial work
    tool_calls = sum(e["kind"] == "tool" for e in trace.events)
    result = {"instance_id": issue["instance_id"], "system": cfg.system, "budget": cfg.token_budget,
              "model": cfg.model, "stop": state.get("stop", "unknown"), "patch": patch,
              "tokens": ledger.used, "input_tokens": ledger.input_tokens, "output_tokens": ledger.output_tokens,
              "cached_tokens": ledger.cached_tokens,
              "by_role": dict(ledger.by_role), "llm_calls": ledger.steps, "max_steps": cfg.max_steps,
              "tool_calls": tool_calls,
              "fix_loops": state.get("fix_loops", 0), "rediagnoses": state.get("rediagnoses", 0),
              "latency_s": round(time.time() - started, 3), **origin}
    trace.emit("end", "system", stop=result["stop"], tokens=result["tokens"], patch_chars=len(patch))
    return result
