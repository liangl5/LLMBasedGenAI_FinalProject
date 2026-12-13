"""Budget-aware handoff: enforced per-role shares, a one-time wrap-up request, and a forced handoff."""
import subprocess

import pytest

from mabench.agent import WRAP_UP
from mabench.budget import Ledger
from mabench.config import RunConfig
from mabench.llm import FakeLLM, LLMResponse, ToolCall, call
from mabench.provenance import prompt_version
from mabench.sample import FIX, ISSUE, TEST, make_repo
from mabench.sandbox import LocalSandbox
from mabench.systems import run_system, turn_allowance
from mabench.trace import Trace


class RoleLLM(FakeLLM):
    """Acts by role, like the pilot: the Architect keeps reading and never finishes unless `obey_wrap_up`."""

    def __init__(self, obey_wrap_up=False):
        super().__init__([])
        self.obey, self.coder_steps = obey_wrap_up, 0

    def complete(self, messages, tools, max_output_tokens, temperature):
        system, last = messages[0]["content"], messages[-1].get("content") or ""
        if "You are the Architect" in system:
            if self.obey and WRAP_UP.strip() in last:
                step = call("finish", summary="root cause: add subtracts in calc.py; fix: return a + b")
            else:
                step = call("read_file", path="big.py", start_line=1 + 200 * (self.calls % 5))
        elif "You are the Coder" in system:
            step = [FIX, call("finish", summary="fixed add")][min(self.coder_steps, 1)]
            self.coder_steps += 1
        else:
            done = any(m["role"] == "tool" for m in messages[2:])
            step = (LLMResponse(tool_calls=[ToolCall("finish", {"summary": "ok", "passed": True})]) if done
                    else call("run_command", command=TEST))
        self.script = [step]
        self.calls, calls = 0, self.calls
        out = super().complete(messages, tools, max_output_tokens, temperature)
        self.calls = calls + 1
        return out


def run(tmp_path, system, llm, budget=60_000):
    repo = make_repo(tmp_path / "repo")
    (repo / "big.py").write_text("value = 1\n" * 1000)
    for args in (["add", "big.py"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "big"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    cfg, trace = RunConfig(system, budget, "scripted"), Trace()
    return run_system(cfg, ISSUE, llm, LocalSandbox(repo), trace, Ledger(budget, cfg.max_steps)), trace


def kinds(trace):
    return [e["kind"] for e in trace.events]


def test_baseline_architect_that_never_finishes_starves_the_team(tmp_path):
    result, trace = run(tmp_path, "baseline", RoleLLM())
    assert result["stop"] in ("token_budget", "max_steps")
    assert set(result["by_role"]) == {"architect"} and result["patch"] == ""


def test_handoff_forces_the_architect_out_and_the_team_fixes_the_bug(tmp_path):
    result, trace = run(tmp_path, "handoff", RoleLLM())
    k = kinds(trace)
    assert "wrap_up" in k and "forced_handoff" in k
    assert k.index("wrap_up") < k.index("forced_handoff")
    assert set(result["by_role"]) == {"architect", "coder", "tester"}
    assert result["stop"] == "finished" and "+    return a + b" in result["patch"]
    share = next(e for e in trace.events if e["kind"] == "role_share" and e["role"] == "architect")
    assert share["allowance"] == int(60_000 * 0.35)
    forced = next(e for e in trace.events if e["kind"] == "handoff" and e["role"] == "architect")
    assert "Forced handoff" in forced["content"] and "big.py" in forced["content"]


def test_an_architect_that_obeys_the_wrap_up_is_not_forced(tmp_path):
    result, trace = run(tmp_path, "handoff", RoleLLM(obey_wrap_up=True))
    k = kinds(trace)
    assert "wrap_up" in k and "forced_handoff" not in k
    first = next(e for e in trace.events if e["kind"] == "handoff" and e["role"] == "architect")
    assert "root cause" in first["content"] and result["stop"] == "finished"


def test_architect_stays_close_to_its_share(tmp_path):
    result, _ = run(tmp_path, "handoff", RoleLLM())
    # One wrap-up call may overshoot; it must stay well under the whole budget.
    assert result["by_role"]["architect"] < 0.5 * 60_000


@pytest.mark.parametrize("role, remaining, expected", [
    ("architect", 400_000, 140_000),              # 0.35 / (0.35 + 0.35 + 0.30)
    ("coder", 260_000, 140_000),                  # 0.35 / (0.35 + 0.30)
    ("tester", 130_000, 60_000),                  # 0.30 / (0.30 + 0.35), room left for another fix round
])
def test_turn_allowance_passes_unused_budget_forward(role, remaining, expected):
    assert turn_allowance(RunConfig("handoff", 400_000, "m"), role, remaining) == expected


def test_handoff_prompt_change_leaves_earlier_systems_untouched():
    assert prompt_version(RunConfig("baseline", 1000, "m")) == "ffc357b6"
    assert prompt_version(RunConfig("single", 1000, "m")) == "ae749257"
