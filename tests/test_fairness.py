"""P0/P1: provenance, billing-project guard, scratch area, role limits, and the shared budget line."""
import sys

import pytest

from mabench import run as run_module
from mabench.budget import Ledger
from mabench.config import CREDIT_CONFIRMED_ENV, PROJECT_ENV, RunConfig
from mabench.llm import FakeLLM, LLMResponse, ToolCall, VertexLLM, call
from mabench.provenance import git_state
from mabench.sample import FIX, HANDOFF, ISSUE, make_repo, script
from mabench.sandbox import SCRATCH, LocalSandbox
from mabench.systems import run_system
from mabench.tools import execute_tool
from mabench.trace import Trace

PASS = LLMResponse(tool_calls=[ToolCall("finish", {"summary": HANDOFF, "passed": True})])


class RecordingLLM(FakeLLM):
    def __init__(self, script):
        super().__init__(script)
        self.seen = []

    def complete(self, messages, tools, max_output_tokens, temperature):
        self.seen.append(messages)
        return super().complete(messages, tools, max_output_tokens, temperature)


def execute(tmp_path, system, steps, llm_cls=FakeLLM, budget=20_000):
    box = LocalSandbox(make_repo(tmp_path / "repo"))
    cfg = RunConfig(system, budget, "scripted")
    llm, trace = llm_cls(steps), Trace()
    return run_system(cfg, ISSUE, llm, box, trace, Ledger(budget, cfg.max_steps)), trace, llm


def test_result_has_provenance(tmp_path):
    result, trace, _ = execute(tmp_path, "improved", script("improved"))
    assert len(result["prompt_version"]) == 8
    assert result["flags"] == {"structured_handoff": False, "shared_record": False, "fix_loop_limit": False,
                               "case_file": True, "escalate": True, "role_budget": True, "code_anchors": True,
                               "edit_checkpoint": True}
    assert "git_commit" in result and "git_dirty" in result and result["started_at"]
    assert trace.events[0]["prompt_version"] == result["prompt_version"]


def test_git_state_detects_tracked_changes_only(tmp_path):
    repo = make_repo(tmp_path / "r")
    assert git_state(repo)["git_dirty"] is False
    (repo / "notes.md").write_text("untracked")
    assert git_state(repo)["git_dirty"] is False
    (repo / "calc.py").write_text("changed\n")
    state = git_state(repo)
    assert state["git_dirty"] is True and len(state["git_commit"]) == 40


def test_paid_run_refuses_dirty_tree(monkeypatch, tmp_path):
    monkeypatch.setattr(run_module, "git_state", lambda: {"git_commit": "abc", "git_dirty": True})
    monkeypatch.setattr(sys, "argv", ["run", "--budgets", "1000", "--exp", str(tmp_path), "--paid", "--model", "m",
                                      "--usd-cap", "1", "--usd-in", "1", "--usd-out", "1"])
    with pytest.raises(SystemExit):
        run_module.main()


def test_vertex_accepts_only_the_configured_project(monkeypatch):
    monkeypatch.setenv(CREDIT_CONFIRMED_ENV, "1")
    monkeypatch.delenv(PROJECT_ENV, raising=False)
    with pytest.raises(PermissionError, match="refusing"):
        VertexLLM("m")
    monkeypatch.setenv(PROJECT_ENV, "my-project")
    assert "projects/my-project/" in VertexLLM("m").url
    with pytest.raises(PermissionError, match="refusing"):
        VertexLLM("m", project="other-project")


def test_tester_and_architect_can_only_write_scratch(tmp_path):
    (tmp_path / "a.py").write_text("x = 1\n")
    box = LocalSandbox(tmp_path)
    for role in ("tester", "architect"):
        assert execute_tool(box, "edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "y"}, role) \
            .startswith("ERROR: refused")
        assert execute_tool(box, "edit_file", {"path": f"{SCRATCH}/{role}.py", "old_text": "", "new_text": "1"},
                            role).startswith("created")
    assert execute_tool(box, "edit_file", {"path": "a.py", "old_text": "x = 1", "new_text": "y"}, "coder") == "edited a.py"


def test_scratch_and_bytecode_never_reach_the_patch(tmp_path):
    repo = make_repo(tmp_path / "repo")
    box = LocalSandbox(repo)
    box.write(f"{SCRATCH}/repro.py", "print(1)\n")
    box.write("pkg/__pycache__/m.cpython-310.pyc", "bytes")
    execute_tool(box, "edit_file", {"path": "calc.py", "old_text": "return a - b", "new_text": "return a + b"})
    patch = box.diff()
    assert "+    return a + b" in patch
    assert SCRATCH not in patch and "__pycache__" not in patch


def test_every_call_shows_the_same_budget_line(tmp_path):
    for system in ("single", "baseline"):
        _, _, llm = execute(tmp_path / system, system, script(system), RecordingLLM)
        assert all("[budget]" in m[-1]["content"] and "of 20000 tokens" in m[-1]["content"] for m in llm.seen)
        assert all("[budget]" not in m[0]["content"] for m in llm.seen), "system prompt must stay cacheable"
        assert "0 of 20000" in llm.seen[0][-1]["content"]


def test_out_of_role_edits_are_refused_and_traced(tmp_path):
    steps = [call("finish", summary=HANDOFF), FIX, call("finish", summary=HANDOFF),
             call("edit_file", path="calc.py", old_text="return a + b", new_text="return 5"),
             call("run_command", command="echo '# tester was here' >> calc.py"), PASS]
    result, trace, _ = execute(tmp_path, "baseline", steps)
    kinds = [e["kind"] for e in trace.events]
    assert "tool_refused" in kinds and "role_violation" in kinds
    assert "+    return a + b" in result["patch"]


def test_prompts_mention_django_runner_and_scratch():
    from mabench.systems import ARCHITECT, CODER, SINGLE, TESTER
    assert all("./tests/runtests.py" in p for p in (SINGLE, ARCHITECT, CODER, TESTER))
    assert SCRATCH in TESTER and SCRATCH in ARCHITECT


def test_same_second_same_size_edit_is_never_hidden_by_bytecode(tmp_path):
    import os
    repo = make_repo(tmp_path / "repo")
    box = LocalSandbox(repo)
    run = f'"{sys.executable}" -c "from calc import add; print(add(2, 3))"'
    execute_tool(box, "edit_file", {"path": "calc.py", "old_text": "return a - b", "new_text": "return a * b"})
    stat = (repo / "calc.py").stat()
    assert box.run(run)[1].strip() == "6"
    execute_tool(box, "edit_file", {"path": "calc.py", "old_text": "return a * b", "new_text": "return a + b"})
    os.utime(repo / "calc.py", ns=(stat.st_atime_ns, stat.st_mtime_ns))  # same mtime and size as before
    assert box.run(run)[1].strip() == "5"
    assert not list(repo.rglob("*.pyc"))


def test_prefix_stays_identical_between_calls_for_caching(tmp_path):
    """With masking off, only the newest message may differ between consecutive calls."""
    cfg = RunConfig("single", 20_000, "scripted", keep_tool_outputs=100)
    llm = RecordingLLM(script("single"))
    run_system(cfg, ISSUE, llm, LocalSandbox(make_repo(tmp_path / "repo")), Trace(), Ledger(20_000, cfg.max_steps))
    assert len(llm.seen) >= 4
    for before, after in zip(llm.seen, llm.seen[1:]):
        assert [m["content"] for m in before[:-1]] == [m["content"] for m in after[:len(before) - 1]]


def test_edits_under_tests_dir_are_not_submitted(tmp_path):
    repo = make_repo(tmp_path / "repo")
    box = LocalSandbox(repo)
    box.write("tests/test_new.py", "def test_x():\n    pass\n")
    execute_tool(box, "edit_file", {"path": "calc.py", "old_text": "return a - b", "new_text": "return a + b"})
    patch = box.diff()
    assert "calc.py" in patch and "tests/test_new.py" not in patch


def test_single_prompt_is_frozen_since_the_pilot():
    """The 2026-12-02 pilot's single-agent runs are reused; changing this prompt would invalidate them."""
    from mabench.provenance import prompt_version
    assert prompt_version(RunConfig("single", 1000, "m")) == "ae749257"


def test_no_role_is_told_to_do_what_it_is_forbidden_to_do():
    from mabench.systems import ARCHITECT, CODER, TESTER
    for prompt in (ARCHITECT, TESTER):
        assert "Do not edit source files" in prompt
        assert "edit the source" not in prompt and "fix the bug in the source code" not in prompt
    assert "edit the source" not in CODER or "implement the fix in the source code" in CODER


def test_architect_knows_its_turn_ends_with_a_handoff_on_a_shared_budget():
    from mabench.systems import ARCHITECT, TEAM_BASE
    assert "call finish" in ARCHITECT and "handoff" in ARCHITECT
    assert "same budget" in ARCHITECT and "whole team shares" in TEAM_BASE
