import pandas as pd
import pytest

from mabench.analysis import holm, mcnemar_exact, paired_tests, plot_resolved, plot_roles, primary_tests, summarize
from mabench.diagnose import trace_metrics


def frame():
    rows = []
    for budget in (50_000, 100_000):
        for cat in ("single", "multi"):
            for i in range(8):
                for system, hit in (("single", i < 6), ("baseline", i < 2), ("improved", i < 4)):
                    roles = {"single": 100} if system == "single" else {"architect": 40, "coder": 40, "tester": 40}
                    rows.append({"instance_id": f"{cat}-{i}", "system": system, "budget": budget, "category": cat,
                                 "resolved": hit, "tokens": 100 + i * (system != "single") * 10,
                                 "latency_s": 2.0, "tool_calls": 5, "by_role": roles})
    return pd.DataFrame(rows)


def test_mcnemar_known_values():
    assert mcnemar_exact(0, 6) == pytest.approx(0.03125)
    assert mcnemar_exact(0, 0) == 1.0


def test_holm_known_values():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_summary_rates_and_cost_per_resolved():
    s = summarize(frame())
    row = s[(s.system == "single") & (s.budget == 50_000) & (s.category == "single")].iloc[0]
    assert row.resolved_rate == 0.75 and row.tokens_per_resolved == pytest.approx(800 / 6)


def test_summary_no_resolved_is_nan_not_infinite():
    df = frame().assign(resolved=False)
    assert summarize(df).tokens_per_resolved.isna().all()


def test_paired_tests_use_common_issues():
    df = frame()
    df = df[~((df.system == "baseline") & (df.instance_id == "single-7"))]
    t = paired_tests(df)
    row = t[(t.a == "baseline") & (t.b == "single") & (t.category == "single") & (t.budget == 50_000)].iloc[0]
    assert row.n == 7 and (row.only_a, row.only_b) == (0, 4)
    assert (t.mcnemar_p_holm >= t.mcnemar_p).all()


def test_primary_tests_pool_categories_and_correct_the_family():
    df = frame()
    df = df[~((df.system == "single") & (df.instance_id == "multi-0"))]
    t = primary_tests(df)
    assert len(t) == 6 and set(t.metric) == {"resolved", "tokens"}
    row = t[(t.b == "baseline") & (t.metric == "resolved") & (t.budget == 50_000)].iloc[0]
    assert row.n == 16 and (row.only_a, row.only_b) == (4, 0) and row.p == pytest.approx(0.125)
    assert t[(t.b == "single") & (t.budget == 50_000)].iloc[0].n == 15
    assert (t.p_holm >= t.p).all()


def test_figures_render(tmp_path):
    df = frame()
    plot_resolved(summarize(df), tmp_path / "r.png")
    plot_roles(df, tmp_path / "t.png")
    assert (tmp_path / "r.png").stat().st_size > 1000 and (tmp_path / "t.png").stat().st_size > 1000


def tool(role, name, ok=True, **args):
    return {"kind": "tool", "role": role, "tool": name, "ok": ok, "args": args}


def test_trace_metrics_find_waste_and_lost_hypothesis():
    events = [{"kind": "llm_request", "role": "architect", "context_chars": 10},
              tool("architect", "read_file", path="a.py"),
              {"kind": "handoff", "role": "architect", "chars": 9, "content": "cause in a.py"},
              {"kind": "llm_request", "role": "coder", "context_chars": 30},
              tool("coder", "read_file", path="a.py"), tool("coder", "read_file", path="a.py"),
              tool("coder", "search", pattern="x"), tool("coder", "search", pattern="x"),
              tool("coder", "edit_file", path="b.py", old_text="", new_text="y"),
              {"kind": "finish", "role": "tester", "passed": False}]
    m = trace_metrics(events)
    assert (m["repeated_reads"], m["repeated_searches"], m["cross_role_repeats"]) == (2, 1, 1)
    assert (m["max_context_chars"], m["handoff_chars"], m["failed_test_rounds"]) == (30, 9, 1)
    assert m["hypothesis_lost"] is True


def test_source_paths_exclude_scratch_and_tests():
    from mabench.diagnose import is_source
    assert is_source("django/forms/fields.py") and is_source("/testbed/django/a.py")
    assert not is_source(".mabench_scratch/repro.py") and not is_source("./.mabench_scratch/x.py")
    assert not is_source("tests/forms_tests/test_x.py") and not is_source("../etc/passwd")


def test_failure_rules_on_known_rows():
    from mabench.diagnose import failure_label
    base = {"resolved": False, "coder_reached": None, "patch_files": ["a.py"], "localization_hit": True,
            "localization_recall": 1.0, "p2p_failures": 0}
    assert failure_label({**base, "resolved": True}) is None
    assert failure_label({**base, "coder_reached": False}) == "architect_used_budget"
    assert failure_label({**base, "patch_files": []}) == "no_source_edit"
    assert failure_label({**base, "localization_hit": False}) == "wrong_location"
    assert failure_label({**base, "localization_recall": 0.5}) == "incomplete_fix"
    assert failure_label({**base, "p2p_failures": 2}) == "regression"
    assert failure_label(base) == "wrong_fix"
    assert failure_label({**base, "p2p_failures": None}) == "unscored"


def test_team_metrics_from_trace():
    from mabench.diagnose import trace_metrics
    ev = [{"kind": "llm_request", "role": "architect", "context_chars": 10},
          {"kind": "llm_response", "role": "architect", "used": 100},
          {"kind": "tool", "role": "architect", "tool": "edit_file", "ok": True, "args": {"path": ".mabench_scratch/r.py"}},
          {"kind": "tool", "role": "architect", "tool": "run_command", "ok": True, "args": {"command": "git log -S x"}},
          {"kind": "handoff", "role": "architect", "chars": 30, "content": "bug in django/a.py"},
          {"kind": "llm_request", "role": "coder", "context_chars": 10},
          {"kind": "llm_response", "role": "coder", "used": 250},
          {"kind": "tool", "role": "coder", "tool": "edit_file", "ok": True, "args": {"path": "django/a.py"}},
          {"kind": "finish", "role": "tester", "passed": True}]
    m = trace_metrics(ev, ["django/a.py"])
    assert m["coder_reached"] is True and m["tester_passed"] is True and m["root_cause_retained"] is True
    assert m["tokens_to_first_source_edit"] == 250 and m["tokens_to_first_gold_edit"] == 250
    assert m["history_commands"] == 1
