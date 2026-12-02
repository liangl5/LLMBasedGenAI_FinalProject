"""A+ (code anchors in the case file), the final improved composition, and the new diagnosis metrics."""
import json

from mabench.budget import Ledger
from mabench.config import RunConfig
from mabench.diagnose import trace_metrics
from mabench.llm import FakeLLM, LLMResponse, ToolCall, call
from mabench.provenance import prompt_version
from mabench.sample import FIX, HANDOFF, ISSUE, REPRO, RUN_REPRO, make_repo
from mabench.sandbox import SCRATCH, LocalSandbox
from mabench.systems import (EXCERPTS_HEADER, anchors_from_reads, new_case, parse_anchors, record_architect,
                             render_excerpts, run_system)
from mabench.trace import Trace

WRONG = call("edit_file", path="calc.py", old_text="return a - b", new_text="return a * b")
UNDO_WRONG = call("edit_file", path="calc.py", old_text="return a * b", new_text="return a + b")
ANCHORED = json.dumps({"root_cause": "add subtracts instead of adding", "relevant_files": ["calc.py"],
                       "findings": [], "anchors": [{"file": "calc.py", "start_line": 1, "end_line": 2}]})


def finish(summary="done", passed=None):
    args = {"summary": summary} if passed is None else {"summary": summary, "passed": passed}
    return LLMResponse(tool_calls=[ToolCall("finish", args)])


class RecordingLLM(FakeLLM):
    def __init__(self, script):
        super().__init__(script)
        self.tasks = []

    def complete(self, messages, tools, max_output_tokens, temperature):
        self.tasks.append((messages[0]["content"], messages[1]["content"]))
        return super().complete(messages, tools, max_output_tokens, temperature)


def execute(tmp_path, system, steps, budget=200_000):
    box = LocalSandbox(make_repo(tmp_path / "repo"))
    cfg = RunConfig(system, budget, "scripted")
    llm, trace = RecordingLLM(steps), Trace()
    return run_system(cfg, ISSUE, llm, box, trace, Ledger(budget, cfg.max_steps)), trace, llm


def coder_tasks(llm):
    """One entry per Coder turn (every call in a turn carries the same task)."""
    return list(dict.fromkeys(task.split("\n\n[budget]")[0] for system, task in llm.tasks
                              if "You are the Coder" in system))


# ---- parsing --------------------------------------------------------------------------------------

def test_parse_anchors_keeps_source_files_and_clamps_lines():
    raw = [{"file": "./calc.py", "start_line": 10, "end_line": 500},
           {"file": f"{SCRATCH}/repro.py", "start_line": 1, "end_line": 5},
           {"file": "tests/test_x.py", "start_line": 1},
           {"file": "calc.py", "start_line": 10, "end_line": 12},       # duplicate location
           {"file": "a.py", "start_line": "7"}, {"file": "b.py", "start_line": 0}, "junk",
           {"file": "c.py", "start_line": 3, "end_line": 1}, {"file": "d.py", "start_line": 1}]
    out = parse_anchors(raw, max_anchors=3, max_lines=60)
    assert [(a["file"], a["start_line"], a["end_line"]) for a in out] == \
        [("calc.py", 10, 69), ("a.py", 7, 7), ("c.py", 3, 3)]
    assert parse_anchors("not a list", 3, 60) == []


def test_fallback_uses_the_last_distinct_source_reads():
    reads = [("a.py", 1), ("b.py", 40), (f"{SCRATCH}/r.py", 1), ("a.py", 1), ("c.py", None), ("d.py", 5)]
    out = anchors_from_reads(reads, max_anchors=3, max_lines=60)
    assert [(a["file"], a["start_line"], a["end_line"]) for a in out] == [("a.py", 1, 60), ("c.py", 1, 60),
                                                                          ("d.py", 5, 64)]
    assert {a["source"] for a in out} == {"reads"}


def test_named_anchors_win_and_a_forced_handoff_falls_back_to_reads():
    limits = (3, 60)
    case = record_architect(new_case(), ANCHORED, ["calc.py"], [("calc.py", 1)], limits)
    assert case["anchors"][0]["source"] == "architect" and case["anchors"][0]["end_line"] == 2
    forced = record_architect(new_case(), "[Forced handoff: ...]", ["big.py"], [("big.py", 201)], limits)
    assert forced["anchors"] == [{"file": "big.py", "start_line": 201, "end_line": 260, "source": "reads"}]
    # Nothing usable in a later turn keeps the anchors already there.
    assert record_architect(case, "", [], [], limits)["anchors"] == case["anchors"]
    # Without A+ the case file gets no anchors.
    assert record_architect(new_case(), ANCHORED, [], [("calc.py", 1)])["anchors"] == []


def test_excerpts_are_numbered_like_read_file_and_capped(tmp_path):
    box = LocalSandbox(make_repo(tmp_path / "repo"))
    anchors = [{"file": "calc.py", "start_line": 1, "end_line": 99, "source": "architect"},
               {"file": "gone.py", "start_line": 1, "end_line": 5, "source": "reads"}]
    text = render_excerpts(anchors, box, 9000)
    assert text.startswith(EXCERPTS_HEADER)
    assert "--- calc.py lines 1-2 of 2 ---\n1: def add(a, b):\n2:     return a - b" in text
    assert "gone.py (not readable now)" in text
    assert render_excerpts([], box, 9000) == ""
    assert len(render_excerpts(anchors, box, 60)) <= 60


# ---- the composed improved team -------------------------------------------------------------------

def test_coder_gets_the_anchored_code_and_fixes_without_reading(tmp_path):
    steps = [finish(ANCHORED), FIX, finish("fixed"), REPRO, RUN_REPRO, finish("verified", True)]
    result, trace, llm = execute(tmp_path, "improved", steps)
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]
    assert "2:     return a - b" in coder_tasks(llm)[0]
    assert not any(e["kind"] == "tool" and e["tool"] == "read_file" and e["role"] == "coder" for e in trace.events)
    anchors = next(e for e in trace.events if e["kind"] == "anchors")
    assert anchors["source"] == ["architect"] and anchors["anchors"][0]["file"] == "calc.py"
    assert any(e["kind"] == "role_share" for e in trace.events)   # the handoff is part of improved


def test_excerpts_show_the_current_code_in_later_rounds(tmp_path):
    steps = [finish(ANCHORED), WRONG, finish("tried"), REPRO, RUN_REPRO, finish("fails", False),
             UNDO_WRONG, finish("fixed"), RUN_REPRO, finish("verified", True)]
    result, trace, llm = execute(tmp_path, "improved", steps)
    first, second = coder_tasks(llm)
    assert "2:     return a - b" in first and "2:     return a * b" in second
    assert result["stop"] == "finished"


def test_systems_without_a_plus_get_no_excerpts(tmp_path):
    steps = [finish(HANDOFF), FIX, finish("done"), call("run_command", command="true"), finish("ok", True)]
    for system in ("baseline", "handoff"):
        _, trace, llm = execute(tmp_path / system, system, list(steps))
        assert not any(EXCERPTS_HEADER in task for _, task in llm.tasks)
        assert not any(e["kind"] == "anchors" for e in trace.events)


def test_earlier_systems_keep_their_prompt_versions():
    assert prompt_version(RunConfig("single", 1000, "m")) == "ae749257"
    assert prompt_version(RunConfig("baseline", 1000, "m")) == "ffc357b6"
    assert prompt_version(RunConfig("handoff", 1000, "m")) == "75fe7450"
    flags = RunConfig("improved", 1000, "m").flags
    assert flags.role_budget and flags.case_file and flags.code_anchors and flags.escalate


# ---- diagnosis metrics ----------------------------------------------------------------------------

def ev(kind, role, **kw):
    return {"kind": kind, "role": role, **kw}


def read(role, path):
    return ev("tool", role, tool="read_file", args={"path": path}, ok=True)


def edit(role, path):
    return ev("tool", role, tool="edit_file", args={"path": path}, ok=True)


def test_metrics_for_loops_escalation_rereads_and_off_plan_edits(tmp_path):
    events = [ev("llm_request", "architect", context_chars=1), read("architect", "a.py"), read("architect", "b.py"),
              ev("anchors", "architect", anchors=[{"file": "a.py"}]),
              ev("handoff", "architect", chars=10, content="fix a.py"),
              ev("llm_request", "coder", context_chars=1), read("coder", "a.py"), read("coder", "c.py"),
              edit("coder", "a.py"),
              ev("patch_snapshot", "tester", digest="x1"), ev("llm_request", "tester", context_chars=1),
              ev("passed_rejected", "tester"), ev("finish", "tester", passed=False),
              ev("llm_request", "coder", context_chars=1), edit("coder", "z.py"),
              ev("patch_snapshot", "tester", digest="x1"), ev("llm_request", "tester", context_chars=1),
              ev("finish", "tester", passed=False), ev("escalate", "tester")]
    m = trace_metrics(events, ["a.py"])
    assert m["tester_rounds"] == 2 and m["unchanged_patch_rounds"] == 1 and m["empty_patch_rounds"] == 0
    assert m["escalations"] == 1 and m["passed_rejected"] == 1
    assert m["coder_reads"] == 2 and m["coder_reread_share"] == 0.5
    assert m["coder_turns_off_plan"] == 1 and m["anchor_files"] == ["a.py"]
    assert m["edit_nudges"] == 0 and m["tester_skipped"] == 0
    assert trace_metrics([ev("edit_nudge", "coder"), ev("tester_skipped", "tester")])["edit_nudges"] == 1
