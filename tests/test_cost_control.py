"""Observation masking, smaller tool windows, cache-aware pricing, and realistic reservations."""
import json

import pytest

from mabench.agent import MASKED, mask_old_outputs
from mabench.budget import Ledger, SpendGuard, estimate_usd
from mabench.config import RunConfig
from mabench.llm import FakeLLM, call, parse_gemini
from mabench.sample import ISSUE, make_repo
from mabench.sandbox import LocalSandbox
from mabench.systems import run_system
from mabench.tools import MAX_READ_LINES, execute_tool
from mabench.trace import Trace


def history(n_tools):
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "task"}]
    for i in range(n_tools):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [], "raw": None},
                 {"role": "tool", "name": "read_file", "content": "x" * 1000, "note": f"read_file(path=f{i}.py)"}]
    return msgs


def test_only_the_last_tool_outputs_stay_in_full():
    msgs = history(6)
    out = mask_old_outputs(msgs, 3)
    tools = [m for m in out if m["role"] == "tool"]
    assert [m["content"] == "x" * 1000 for m in tools] == [False] * 3 + [True] * 3
    assert "read_file(path=f0.py)" in tools[0]["content"] and tools[0]["content"].startswith(MASKED[:20])
    assert msgs[3]["content"] == "x" * 1000, "stored history is never modified"
    assert len(out) == len(msgs) and [m["role"] for m in out] == [m["role"] for m in msgs]


def test_masking_keeps_context_flat_in_a_real_run(tmp_path):
    (repo := make_repo(tmp_path / "repo")).joinpath("big.py").write_text("y = 1\n" * 1000)
    steps = [call("read_file", path="big.py", start_line=1 + 200 * i) for i in range(5)] * 2
    steps += [call("finish", summary="done")]
    cfg = RunConfig("single", 500_000, "scripted")
    trace = Trace()
    run_system(cfg, ISSUE, FakeLLM(steps), LocalSandbox(repo), trace, Ledger(500_000, cfg.max_steps))
    ctx = [e["context_chars"] for e in trace.events if e["kind"] == "llm_request"]
    assert max(ctx[5:]) < ctx[4] * 1.3, f"context should plateau, got {ctx}"


def test_read_window_is_200_lines(tmp_path):
    (tmp_path / "a.py").write_text("\n".join(f"line{i}" for i in range(1, 1001)))
    out = execute_tool(LocalSandbox(tmp_path), "read_file", {"path": "a.py", "start_line": 1})
    assert MAX_READ_LINES == 200 and "200: line200" in out and "201: line201" not in out


def test_cached_tokens_are_parsed_and_priced_lower(tmp_path):
    r = parse_gemini({"candidates": [{"content": {"parts": [{"text": "ok"}]}}],
                      "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 800,
                                        "candidatesTokenCount": 10, "thoughtsTokenCount": 40}})
    assert (r.input_tokens, r.cached_tokens, r.output_tokens) == (1000, 800, 50)
    guard = SpendGuard(tmp_path / "spend.jsonl", 10, 1.0, 10.0, 0.1)
    ledger = Ledger(10_000, 10, guard.add)
    ledger.charge("single", r.input_tokens, r.output_tokens, r.cached_tokens)
    assert ledger.used == 1050 and ledger.cached_tokens == 800, "budget counts cached input fully"
    assert guard.total == pytest.approx((200 * 1.0 + 800 * 0.1 + 50 * 10.0) / 1e6)
    assert json.loads((tmp_path / "spend.jsonl").read_text())["cached"] == 800


def test_reservation_uses_a_realistic_output_share():
    assert estimate_usd(1_000_000, 1.5, 7.5) == pytest.approx(0.9 * 1.5 + 0.1 * 7.5)
