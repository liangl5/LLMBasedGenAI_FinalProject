"""Improvement A (case file) and B (verified tests + escalation), and per-system prompt versions."""
import json

from mabench import systems
from mabench.budget import Ledger
from mabench.config import RunConfig
from mabench.llm import FakeLLM, LLMResponse, ToolCall, call
from mabench.provenance import prompt_version
from mabench.sample import ARCH_CASE, FIX, HANDOFF, ISSUE, REPRO, RUN_REPRO, TEST, make_repo
from mabench.sandbox import LocalSandbox
from mabench.systems import new_case, record_architect, record_coder, record_tester, render_case, run_system
from mabench.trace import Trace

WRONG = call("edit_file", path="calc.py", old_text="return a - b", new_text="return a * b")
UNDO_WRONG = call("edit_file", path="calc.py", old_text="return a * b", new_text="return a + b")


def finish(summary="done", passed=None):
    args = {"summary": summary} if passed is None else {"summary": summary, "passed": passed}
    return LLMResponse(tool_calls=[ToolCall("finish", args)])


class RecordingLLM(FakeLLM):
    def __init__(self, script):
        super().__init__(script)
        self.tasks = []

    def complete(self, messages, tools, max_output_tokens, temperature):
        self.tasks.append(messages[1]["content"])
        return super().complete(messages, tools, max_output_tokens, temperature)


def execute(tmp_path, system, steps, budget=50_000):
    box = LocalSandbox(make_repo(tmp_path / "repo"))
    cfg = RunConfig(system, budget, "scripted")
    llm, trace = RecordingLLM(steps), Trace()
    return run_system(cfg, ISSUE, llm, box, trace, Ledger(budget, cfg.max_steps)), trace, llm


def roles(trace):
    return [e["role"] for e in trace.events if e["kind"] == "finish"]


# ---- A: case file -------------------------------------------------------------------------------

def test_root_cause_reaches_coder_in_round_three(tmp_path):
    failing_round = [WRONG, finish("tried"), call("run_command", command=TEST), finish("still wrong", False)]
    steps = [call("read_file", path="calc.py"), finish(ARCH_CASE)]
    steps += failing_round + [finish("again"), call("run_command", command=TEST), finish("no", False)]
    steps += [UNDO_WRONG, finish("fixed"), call("run_command", command=TEST), finish("ok", True)]
    result, trace, llm = execute(tmp_path, "improved-no-B", steps)
    assert result["stop"] == "finished"
    round_three = [t for t in llm.tasks if "Attempt 2: edited nothing; verdict failed" in t and "Attempt 3" not in t]
    assert round_three, "the third Coder turn must see both failed attempts"
    assert "add subtracts instead of adding" in round_three[0] and "exit 1" in round_three[0]


def test_case_file_keeps_root_cause_under_truncation():
    case = record_architect(new_case(), ARCH_CASE, ["calc.py"])
    for i in range(20):
        case = record_coder(case, "x" * 400, [f"f{i}.py"], [])
        case = record_tester(case, "y" * 400, [{"command": "run", "exit": 1, "tail": "E" * 1500}], "failed")
    text = render_case(case, 2000)
    assert len(text) <= 2000
    assert "add subtracts instead of adding" in text and "Attempt 20" in text


def test_unusable_architect_reply_never_erases_root_cause():
    case = record_architect(new_case(), ARCH_CASE, [])
    assert record_architect(case, "", [])["root_cause"] == "add subtracts instead of adding"
    assert record_architect(case, "{}", [])["root_cause"] == "add subtracts instead of adding"
    replaced = record_architect(case, json.dumps({"root_cause": "something else"}), [])
    assert replaced["root_cause"] == "something else"
    assert replaced["rejected_root_causes"] == ["add subtracts instead of adding"]


def test_baseline_has_no_case_file(tmp_path):
    steps = [finish(HANDOFF), FIX, finish("done"), call("run_command", command=TEST), finish("ok", True)]
    _, trace, llm = execute(tmp_path, "baseline", steps)
    assert not any("Case file" in t for t in llm.tasks)
    assert not any(e["kind"] == "case_file" for e in trace.events)


# ---- B: verified pass and escalation ------------------------------------------------------------

def test_pass_without_any_test_evidence_is_rejected(tmp_path):
    steps = [finish(HANDOFF), FIX, finish("done"), call("run_command", command="cat calc.py"), finish("ok", True),
             finish("nothing to change"), REPRO, RUN_REPRO, finish("verified", True)]
    result, trace, _ = execute(tmp_path, "improved-no-A", steps)
    assert any(e["kind"] == "passed_rejected" for e in trace.events)
    assert result["stop"] == "finished" and result["fix_loops"] == 1


def test_pass_backed_by_a_passing_test_run_is_accepted(tmp_path):
    # pilot4 rejected correct patches like this one because no reproduction script had been run.
    steps = [finish(HANDOFF), FIX, finish("done"), call("run_command", command=TEST), finish("ok", True)]
    result, trace, _ = execute(tmp_path, "improved-no-A", steps)
    assert not any(e["kind"] == "passed_rejected" for e in trace.events)
    assert result["stop"] == "finished" and result["fix_loops"] == 0


def test_escalation_sends_team_back_to_architect(tmp_path):
    fail = [REPRO, RUN_REPRO, finish("repro still fails", False)]
    steps = [finish(json.dumps({"root_cause": "wrong idea"})), WRONG, finish("tried"), *fail,
             finish("tried again"), RUN_REPRO, finish("still fails", False),
             finish(ARCH_CASE), UNDO_WRONG, finish("fixed"), RUN_REPRO, finish("verified", True)]
    result, trace, llm = execute(tmp_path, "improved", steps)
    assert roles(trace) == ["architect", "coder", "tester", "coder", "tester", "architect", "coder", "tester"]
    assert result["stop"] == "finished" and result["rediagnoses"] == 1
    assert any(e["kind"] == "escalate" for e in trace.events)
    assert systems.REDIAGNOSE in llm.tasks[[i for i, t in enumerate(llm.tasks) if systems.REDIAGNOSE in t][0]]
    last_case = [e for e in trace.events if e["kind"] == "case_file"][-1]
    assert last_case["rejected"] == 1


def test_escalation_stops_after_rediagnosis_fails(tmp_path):
    round_ = [finish("try"), RUN_REPRO, finish("fails", False)]
    steps = [REPRO, finish(HANDOFF), *round_, *round_, finish(HANDOFF), *round_, *round_]
    result, trace, _ = execute(tmp_path, "improved", steps)
    assert result["stop"] == "escalation_exhausted" and result["fix_loops"] == 4


def test_baseline_never_escalates(tmp_path):
    round_ = [finish("try"), call("run_command", command=TEST), finish("fails", False)]
    steps = [finish(HANDOFF), *round_, *round_, *round_, FIX, finish("fixed"), call("run_command", command=TEST),
             finish("ok", True)]
    result, trace, _ = execute(tmp_path, "baseline", steps)
    assert result["stop"] == "finished" and result["fix_loops"] == 3
    assert roles(trace).count("architect") == 1


# ---- provenance ---------------------------------------------------------------------------------

def test_prompt_version_is_per_system(monkeypatch):
    base, single, improved = (RunConfig(s, 1000, "m") for s in ("baseline", "single", "improved"))
    before = {c.system: prompt_version(c) for c in (base, single, improved)}
    monkeypatch.setattr(systems, "CASE_ALL", systems.CASE_ALL + " changed")
    assert prompt_version(base) == before["baseline"] and prompt_version(single) == before["single"]
    assert prompt_version(improved) != before["improved"]
    assert len({before["baseline"], before["single"], before["improved"]}) == 3
