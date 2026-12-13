import json

import pytest

from mabench.merge import MergeError, merge


def _run(root, system, budget, iid, commit="c1", version="v1", dirty=False):
    cell = root / system / str(budget) / iid
    cell.mkdir(parents=True)
    (cell / "result.json").write_text(json.dumps({"system": system, "budget": budget, "instance_id": iid,
                                                  "git_commit": commit, "git_dirty": dirty,
                                                  "prompt_version": version, "patch": ""}))
    (cell / "trace.jsonl").write_text("")


def _scored(root, label, ids, resolved):
    (root / f"{label}.mabench_{label}.json").write_text(json.dumps({"submitted_ids": ids}))
    old = json.loads((root / "resolved.json").read_text()) if (root / "resolved.json").exists() else {}
    old[label] = resolved
    (root / "resolved.json").write_text(json.dumps(old))
    for iid in ids:
        case = root / "logs" / "run_evaluation" / f"mabench_{label}" / label / iid
        case.mkdir(parents=True)
        (case / "report.json").write_text("{}")


def _machine(root, ids, resolved, **kw):
    for iid in ids:
        _run(root, "single", 400000, iid, **kw)
    _scored(root, "single__400000", ids, resolved)
    (root / "spend.jsonl").write_text(json.dumps({"usd": 1.5}) + "\n")


def test_merge_combines_runs_logs_and_resolved(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _machine(a, ["d-1", "d-2"], ["d-1"])
    _machine(b, ["d-3"], ["d-3"])
    report = merge([a, b], tmp_path / "out")
    out = tmp_path / "out"
    assert report["runs"] == 3 and report["spend_total_usd"] == 3.0 and not report["unscored"]
    assert json.loads((out / "resolved.json").read_text()) == {"single__400000": ["d-1", "d-3"]}
    assert (out / "single" / "400000" / "d-3" / "trace.jsonl").exists()
    assert (out / "logs" / "run_evaluation" / "mabench_single__400000" / "single__400000" / "d-2").is_dir()
    assert (out / "spend_a.jsonl").exists() and (out / "merge.json").exists()


def test_merge_flags_unscored_runs(tmp_path):
    a = tmp_path / "a"
    _machine(a, ["d-1"], [])
    _run(a, "single", 400000, "d-9")  # finished after evaluate ran
    assert merge([a], tmp_path / "out")["unscored"] == ["single/400000/d-9"]


@pytest.mark.parametrize("kw", [{"commit": "c2"}, {"version": "v2"}])
def test_merge_refuses_mixed_code_or_prompts(tmp_path, kw):
    a, b = tmp_path / "a", tmp_path / "b"
    _machine(a, ["d-1"], [])
    _machine(b, ["d-2"], [], **kw)
    with pytest.raises(MergeError):
        merge([a, b], tmp_path / "out")


def test_merge_refuses_duplicates_dirty_runs_and_unscored_folders(tmp_path):
    a, b, c, d = (tmp_path / x for x in "abcd")
    _machine(a, ["d-1"], [])
    _machine(b, ["d-1"], [])
    with pytest.raises(MergeError, match="both"):
        merge([a, b], tmp_path / "o1")
    _machine(c, ["d-2"], [], dirty=True)
    with pytest.raises(MergeError, match="dirty"):
        merge([c], tmp_path / "o2")
    _run(d, "single", 400000, "d-3")
    with pytest.raises(MergeError, match="resolved.json"):
        merge([d], tmp_path / "o3")


def test_progress_counts_finished_failed_resolved_and_spend(tmp_path):
    from mabench.progress import progress
    _machine(tmp_path, ["d-1", "d-2"], ["d-2"])
    (tmp_path / "single" / "400000" / "d-3").mkdir()
    (tmp_path / "single" / "400000" / "d-3" / "error.json").write_text("{}")
    (tmp_path / "single" / "400000" / "d-1" / "error.json").write_text("{}")  # retried and finished
    assert progress(tmp_path) == {"done": {"single__400000": 2}, "failed": {"single__400000": 1},
                                  "resolved": {"single__400000": 1}, "spend_usd": 1.5}
