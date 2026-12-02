"""Pre-freeze changes from pilot4: step limit scaled with budget, Coder edit checkpoint, evidence-based acceptance,
and no Tester turn on an empty patch."""
import json

from mabench.agent import EDIT_NOW
from mabench.budget import Ledger
from mabench.config import RunConfig
from mabench.llm import FakeLLM, LLMResponse, ToolCall, call
from mabench.provenance import prompt_version
from mabench.sample import FIX, HANDOFF, ISSUE, REPRO, RUN_REPRO, TEST, make_repo
from mabench.sandbox import SCRATCH, LocalSandbox
from mabench.systems import NO_PATCH, run_system, verified_pass
from mabench.trace import Trace

EDIT_MARK = EDIT_NOW.split("]")[0]  # "[progress"


def finish(summary="done", passed=None):
    args = {"summary": summary} if passed is None else {"summary": summary, "passed": passed}
    return LLMResponse(tool_calls=[ToolCall("finish", args)])


def run(tmp_path, system, llm, budget=200_000):
    cfg, trace = RunConfig(system, budget, "scripted"), Trace()
    box = LocalSandbox(make_repo(tmp_path / "repo"))
    return run_system(cfg, ISSUE, llm, box, trace, Ledger(budget, cfg.max_steps)), trace


def kinds(trace):
    return [e["kind"] for e in trace.events]


# ---- step limit ---------------------------------------------------------------------------------

def test_step_limit_scales_with_budget_and_keeps_400k_runs_unchanged():
    assert RunConfig("single", 400_000, "m").max_steps == 80
    assert RunConfig("baseline", 800_000, "m").max_steps == 160
    assert RunConfig("improved", 20_000, "m").max_steps == 80
    assert RunConfig("single", 800_000, "m", max_steps=50).max_steps == 50


# ---- edit checkpoint ----------------------------------------------------------------------------

class ReadingCoder(FakeLLM):
    """Architect hands off; the Coder keeps reading until it is told to edit, then edits; the Tester runs tests."""

    def __init__(self):
        super().__init__([])
        self.nudged_at = None

    def complete(self, messages, tools, max_output_tokens, temperature):
        system, last = messages[0]["content"], messages[-1].get("content") or ""
        if "You are the Architect" in system:
            step = finish(HANDOFF)
        elif "You are the Coder" in system:
            edited = any(m["role"] == "tool" and m["name"] == "edit_file" for m in messages)
            told = any(EDIT_MARK in (m.get("content") or "") for m in messages)
            if told and self.nudged_at is None:
                self.nudged_at = self.calls
            step = finish("fixed") if edited else (FIX if told else call("read_file", path="calc.py"))
        else:
            ran = any(m["role"] == "tool" for m in messages[2:])
            step = finish("ok", True) if ran else call("run_command", command=TEST)
        self.script, calls = [step], self.calls
        self.calls = 0
        out = super().complete(messages, tools, max_output_tokens, temperature)
        self.calls = calls + 1
        return out


def test_coder_that_only_reads_is_told_once_to_edit(tmp_path):
    llm = ReadingCoder()
    result, trace = run(tmp_path, "improved", llm, budget=60_000)
    assert kinds(trace).count("edit_nudge") == 1
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]


def test_systems_without_the_checkpoint_never_nudge(tmp_path):
    for system in ("baseline", "handoff", "improved-no-A"):
        _, trace = run(tmp_path / system, system, ReadingCoder(), budget=30_000)
        assert "edit_nudge" not in kinds(trace)


class LockedCoder(FakeLLM):
    """After the checkpoint the Coder tries to keep investigating, then edits and runs the tests."""

    AFTER = [call("search", pattern="add"), call("read_file", path="test_calc.py"),
             call("run_command", command="cat calc.py"), call("read_file", path="calc.py"), FIX,
             call("run_command", command=TEST)]

    def __init__(self):
        super().__init__([])
        self.after, self.told = list(self.AFTER), False

    def complete(self, messages, tools, max_output_tokens, temperature):
        system = messages[0]["content"]
        if "You are the Architect" in system:
            step = finish(HANDOFF)
        elif "You are the Coder" in system:
            # The nudge rides on a tool output that is masked later, so remember having seen it.
            self.told = self.told or any(EDIT_MARK in (m.get("content") or "") for m in messages)
            if not self.told:
                step = call("read_file", path="calc.py")
            else:
                step = self.after.pop(0) if self.after else finish("fixed")
        else:
            ran = any(m["role"] == "tool" for m in messages[2:])
            step = finish("ok", True) if ran else call("run_command", command=TEST)
        self.script, calls = [step], self.calls
        self.calls = 0
        out = super().complete(messages, tools, max_output_tokens, temperature)
        self.calls = calls + 1
        return out


def test_after_the_checkpoint_only_editing_and_known_reads_work_until_the_first_edit(tmp_path):
    result, trace = run(tmp_path, "improved", LockedCoder(), budget=60_000)
    events = [e for e in trace.events if e["role"] == "coder"]
    nudge = next(i for i, e in enumerate(events) if e["kind"] == "edit_nudge")
    after = [e for e in events[nudge:] if e["kind"] in ("tool", "edit_lock_refused")]
    assert [e["tool"] for e in after if e["kind"] == "edit_lock_refused"] == ["search", "read_file", "run_command"]
    tools = [(e["tool"], e["ok"]) for e in after if e["kind"] == "tool"]
    assert tools[:6] == [("search", False), ("read_file", False), ("run_command", False),
                         ("read_file", True), ("edit_file", True), ("run_command", True)]  # unlocked after the edit
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]


class NoopCoder(LockedCoder):
    """After the checkpoint the Coder first 'edits' without changing anything, then tries to search, then edits."""

    AFTER = [call("edit_file", path="calc.py", old_text="return a - b", new_text="return a - b"),
             call("search", pattern="add"), FIX, call("run_command", command=TEST)]


def test_a_no_op_edit_does_not_lift_the_edit_lock(tmp_path):
    result, trace = run(tmp_path, "improved", NoopCoder(), budget=60_000)
    events = [e for e in trace.events if e["role"] == "coder"]
    nudge = next(i for i, e in enumerate(events) if e["kind"] == "edit_nudge")
    refused = [(e["tool"], e.get("noop", False)) for e in events[nudge:] if e["kind"] == "edit_lock_refused"]
    assert refused == [("edit_file", True), ("search", False)]
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]


def test_anchored_files_stay_readable_under_the_lock():
    from mabench.agent import _locked_out
    readable = {"django/db/models/expressions.py"}
    assert not _locked_out("read_file", {"path": "./django/db/models/expressions.py"}, readable)
    assert _locked_out("read_file", {"path": "django/db/backends/base/operations.py"}, readable)
    assert _locked_out("search", {"pattern": "x"}, readable)
    assert not _locked_out("edit_file", {"path": "anything.py"}, readable)


# ---- B: verdict lock -----------------------------------------------------------------------------

class DebuggingTester(FakeLLM):
    """The Tester keeps rewriting a reproduction script until the verdict checkpoint, then tries to keep going."""

    AFTER = [call("read_file", path="calc.py"), REPRO, call("run_command", command="cat calc.py"),
             call("run_command", command=TEST), finish("tests pass", True)]

    def __init__(self):
        super().__init__([])
        self.after, self.told = list(self.AFTER), False

    def complete(self, messages, tools, max_output_tokens, temperature):
        system = messages[0]["content"]
        if "You are the Architect" in system:
            step = finish(HANDOFF)
        elif "You are the Coder" in system:
            edited = any(m["role"] == "tool" and m["name"] == "edit_file" for m in messages)
            step = finish("fixed") if edited else FIX
        else:
            self.told = self.told or any("[verdict]" in (m.get("content") or "") for m in messages)
            step = (self.after.pop(0) if self.after else finish("done", True)) if self.told else REPRO
        self.script, calls = [step], self.calls
        self.calls = 0
        out = super().complete(messages, tools, max_output_tokens, temperature)
        self.calls = calls + 1
        return out


def test_after_the_verdict_checkpoint_only_test_runs_and_finish_work(tmp_path):
    result, trace = run(tmp_path, "improved", DebuggingTester(), budget=60_000)
    events = [e for e in trace.events if e["role"] == "tester"]
    assert [e["kind"] for e in events].count("verdict_nudge") == 1
    after = events[next(i for i, e in enumerate(events) if e["kind"] == "verdict_nudge"):]
    assert [e["tool"] for e in after if e["kind"] == "verdict_lock_refused"] == ["read_file", "edit_file", "run_command"]
    assert [(e["tool"], e["ok"]) for e in after if e["kind"] == "tool"][-1] == ("run_command", True)
    assert "forced_handoff" not in [e["kind"] for e in events]
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]


def test_systems_without_b_have_no_verdict_checkpoint(tmp_path):
    for system in ("handoff", "improved-no-B"):
        _, trace = run(tmp_path / system, system, DebuggingTester(), budget=30_000)
        assert "verdict_nudge" not in kinds(trace)


# ---- B: evidence and empty patches --------------------------------------------------------------

def test_evidence_is_a_test_run_or_a_scratch_script():
    ok, bad = {"exit": 0, "tail": ""}, {"exit": 1, "tail": ""}
    assert verified_pass([{**ok, "command": "./tests/runtests.py --settings=test_sqlite forms_tests"}])
    assert verified_pass([{**ok, "command": f"python {SCRATCH}/repro.py"}])
    assert not verified_pass([{**ok, "command": "git diff"}, {**ok, "command": "cat x.py"}])
    assert verified_pass([{**ok, "command": f'PYTHONPATH=. "/v/bin/python3" {SCRATCH}/repro.py'}])
    assert verified_pass([{**ok, "command": '"/v/bin/python" test_calc.py'}])
    # only mentioning a scratch or test file is not evidence (pilot6 counted these)
    for cmd in (f"mkdir -p {SCRATCH}", f"cat {SCRATCH}/test_x.py", "cat tests/test_x.py",
                f"python3 -c \"import os; os.makedirs('{SCRATCH}')\""):
        assert not verified_pass([{**ok, "command": cmd}]), cmd
    assert not verified_pass([{**ok, "command": "python -m pytest a"}, {**bad, "command": f"python {SCRATCH}/r.py"}])
    assert not verified_pass([])


def test_empty_patch_skips_the_tester_and_repeated_empty_rounds_escalate(tmp_path):
    steps = [finish(HANDOFF), finish("looked around"), finish("still looking"),     # two empty Coder turns
             finish(json.dumps({"root_cause": "add subtracts"})), FIX, finish("fixed"),
             call("run_command", command=TEST), finish("ok", True)]
    llm = FakeLLM(steps)
    result, trace = run(tmp_path, "improved", llm)
    k = kinds(trace)
    assert k.count("tester_skipped") == 2 and "escalate" in k
    finishes = [e["role"] for e in trace.events if e["kind"] == "finish"]
    assert finishes == ["architect", "coder", "coder", "architect", "coder", "tester"]
    assert result["stop"] == "finished" and result["rediagnoses"] == 1
    # two skipped rounds and the real Tester turn each update the case file
    assert sum(e["kind"] == "case_file" and e["role"] == "tester" for e in trace.events) == 3


def test_empty_patch_still_reaches_the_tester_without_b(tmp_path):
    steps = [finish(HANDOFF), finish("looked around"), call("run_command", command=TEST), finish("fails", False),
             FIX, finish("fixed"), call("run_command", command=TEST), finish("ok", True)]
    result, trace = run(tmp_path, "baseline", FakeLLM(steps))
    assert "tester_skipped" not in kinds(trace) and result["stop"] == "finished"


def test_earlier_systems_keep_their_prompt_versions():
    assert prompt_version(RunConfig("single", 1000, "m")) == "ae749257"
    assert prompt_version(RunConfig("baseline", 1000, "m")) == "ffc357b6"
    assert prompt_version(RunConfig("handoff", 1000, "m")) == "75fe7450"
    assert NO_PATCH
