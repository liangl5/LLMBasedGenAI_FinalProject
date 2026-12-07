"""Demo viewer: data access, the bundled runs, and a smoke test of the HTTP server."""
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from mabench.demo import BUNDLE, SHOWCASE, Grade, Live, export, handler, list_runs, overview, read_run, sample_live
from mabench.llm import FakeLLM, call
from mabench.replay import LIVE_PREFIX, replay, responses
from mabench.sample import ISSUE, make_repo, run_sample
from mabench.sandbox import LocalSandbox


def _cell(root, system, budget, iid, tokens=100, events=None):
    cell = root / system / str(budget) / iid
    cell.mkdir(parents=True)
    events = events or [{"kind": "start"}, {"kind": "end", "stop": "finished", "tokens": tokens}]
    (cell / "trace.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (cell / "result.json").write_text(json.dumps({"system": system, "budget": budget, "instance_id": iid,
                                                  "tokens": tokens, "stop": "finished", "patch": ""}))


def test_runs_from_several_folders_first_one_wins(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    _cell(a, "single", 400000, "d-1", tokens=1)
    _cell(b, "single", 400000, "d-1", tokens=2)
    _cell(b, "baseline", 400000, "d-1")
    assert [r["system"] for r in list_runs([a, b])] == ["baseline", "single"]
    assert read_run([a, b], "single", "400000", "d-1")["result"]["tokens"] == 1


def test_run_reports_official_verdict_only_when_scored(tmp_path):
    _cell(tmp_path, "single", 400000, "d-1")
    _cell(tmp_path, "single", 400000, "d-2")
    assert read_run(tmp_path, "single", "400000", "d-1")["resolved"] is None
    (tmp_path / "resolved.json").write_text(json.dumps({"single__400000": ["d-2"]}))
    assert read_run(tmp_path, "single", "400000", "d-1")["resolved"] is False
    assert read_run(tmp_path, "single", "400000", "d-2")["resolved"] is True
    _cell(tmp_path, "single", 400000, "live__d-2")
    assert read_run(tmp_path, "single", "400000", "live__d-2")["resolved"] is None
    with pytest.raises(KeyError):
        read_run(tmp_path, "..", "..", "secret")


def test_overview_counts_resolved_from_files(tmp_path):
    for iid in ("d-1", "d-2", "d-3"):
        _cell(tmp_path, "improved", 400000, iid, tokens=10)
    (tmp_path / "resolved.json").write_text(json.dumps({"improved__400000": ["d-1", "d-3", "elsewhere"]}))
    [row] = overview(tmp_path)["totals"]
    assert row == {"system": "improved", "budget": "400000", "n": 3, "median_tokens": 10, "resolved": 2}


def test_export_copies_all_results_but_only_chosen_traces(tmp_path):
    src, out = tmp_path / "src", tmp_path / "out"
    _cell(src, "single", 400000, "d-1")
    _cell(src, "single", 400000, "d-2")
    (src / "resolved.json").write_text("{}")
    assert export(src, out, {"d-1"}) == {"results": 2, "traces": 1}
    assert (out / "single/400000/d-2/result.json").exists() and not (out / "single/400000/d-2/trace.jsonl").exists()


def test_bundle_has_showcase_traces_and_main_result():
    """The shipped bundle must replay every showcase bug and reproduce the 400k headline."""
    runs = list_runs(BUNDLE)
    for s in json.loads(SHOWCASE.read_text()):
        systems = {r["system"] for r in runs if r["instance"] == s["instance"] and r["budget"] == s["budget"]}
        assert {"single", "baseline", "improved"} <= systems, s["instance"]
    totals = {(t["system"], t["budget"]): t for t in overview(BUNDLE)["totals"]}
    assert [totals[(s, "400000")]["resolved"] for s in ("improved", "single", "baseline")] == [24, 21, 17]
    assert all(totals[(s, "400000")]["n"] == 50 for s in ("improved", "single", "baseline"))


def test_fake_llm_delay_slows_each_call():
    llm = FakeLLM([call("finish", summary="x")], delay=0.05)
    t = time.monotonic()
    llm.complete([], [], 100, 0)
    assert time.monotonic() - t >= 0.05


def _get(base, path, method="GET"):
    req = urllib.request.Request(base + path, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_server_smoke(tmp_path, monkeypatch):
    run_sample(tmp_path / "recorded")
    monkeypatch.setattr("mabench.demo.LIVE_DELAY_S", 0)
    live = Live(tmp_path / "live", sample_live)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler([tmp_path / "recorded"], live))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, page = _get(base, "/")
        assert status == 200 and b"Same bug, same token budget" in page
        assert len(json.loads(_get(base, "/api/runs")[1])) == 3
        q = f"/api/run?system=improved&budget=20000&instance={ISSUE['instance_id']}"
        run = json.loads(_get(base, q)[1])
        assert run["events"][-1]["kind"] == "end" and "return a + b" in run["result"]["patch"]
        assert _get(base, "/api/run?system=..&budget=..&instance=x")[0] == 404
        assert _get(base, "/api/live", "POST")[0] == 200
        for t in live.threads:
            t.join(timeout=30)
        assert live.error is None and len(list_runs(tmp_path / "live")) == 3
    finally:
        server.shutdown()


FAKE_HARNESS = """
import argparse, json, pathlib
p = argparse.ArgumentParser()
for a in ("--dataset_name", "--split", "--predictions_path", "--max_workers", "--run_id"):
    p.add_argument(a)
p.add_argument("--instance_ids", nargs="+")
a = p.parse_args()
pred = json.loads(pathlib.Path(a.predictions_path).read_text())
d = pathlib.Path("logs/run_evaluation", a.run_id, pred["model_name_or_path"], pred["instance_id"])
d.mkdir(parents=True)
(d / "run_instance.log").write_text("2026-01-01 - INFO - Container started\\n")
ok = "return a + b" in pred["model_patch"]
(d / "report.json").write_text(json.dumps({pred["instance_id"]: {"resolved": ok, "tests_status": {
    "FAIL_TO_PASS": {"success": ["t_bug"] if ok else [], "failure": [] if ok else ["t_bug"]},
    "PASS_TO_PASS": {"success": ["t_old"], "failure": []}}}}))
print("Evaluation done")
"""


def test_official_check_runs_the_harness_on_a_recorded_patch(tmp_path, monkeypatch):
    fake = tmp_path / "fake" / "swebench" / "harness"
    fake.mkdir(parents=True)
    for pkg in (fake.parent, fake):
        (pkg / "__init__.py").write_text("")
    (fake / "run_evaluation.py").write_text(FAKE_HARNESS)
    monkeypatch.syspath_prepend(str(tmp_path / "fake"))
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "fake"))
    run_sample(tmp_path / "recorded")
    grade = Grade(tmp_path / "grading")
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler([tmp_path / "recorded"], None, grade))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    iid = ISSUE["instance_id"]
    try:
        assert _get(base, "/api/grade?system=..&budget=20000&instance=x", "POST")[0] == 404
        assert _get(base, f"/api/grade?system=baseline&budget=20000&instance={iid}", "POST")[0] in (200, 503)
        while grade.running():
            time.sleep(0.05)
        assert _get(base, f"/api/grade?system=improved&budget=20000&instance={iid}", "POST")[0] == 200
        for _ in range(200):
            status = json.loads(_get(base, "/api/grade")[1])
            if not status["running"]:
                break
            time.sleep(0.05)
        assert status["error"] is None, status
        assert status["report"]["resolved"] is True
        assert status["report"]["FAIL_TO_PASS"] == {"pass": 1, "fail": 0, "failed": []}
    finally:
        server.shutdown()


@pytest.mark.parametrize("system", ["single", "baseline", "improved"])
def test_replay_reruns_the_framework_and_reproduces_the_recorded_run(tmp_path, system):
    """Replaying a run's recorded replies through the real framework gives the same events, tokens and patch."""
    run_sample(tmp_path / "recorded", systems=(system,))
    cell = tmp_path / "recorded" / system / "20000" / ISSUE["instance_id"]
    recorded = [json.loads(line) for line in (cell / "trace.jsonl").read_text().splitlines()]
    assert len(responses(recorded)) == sum(e["kind"] == "llm_response" for e in recorded)
    result = replay(cell / "trace.jsonl", ISSUE["instance_id"], system, 20000, tmp_path / "live",
                    sandbox=LocalSandbox(make_repo(tmp_path / "repo")), problem_statement=ISSUE["problem_statement"])
    again = tmp_path / "live" / system / "20000" / (LIVE_PREFIX + ISSUE["instance_id"]) / "trace.jsonl"
    events = [json.loads(line) for line in again.read_text().splitlines()]
    assert [(e["kind"], e["role"]) for e in events] == [(e["kind"], e["role"]) for e in recorded]
    assert result["patch"] == json.loads((cell / "result.json").read_text())["patch"]
    assert result["tokens"] == json.loads((cell / "result.json").read_text())["tokens"]


def test_replay_reads_the_shipped_trace_of_the_live_bug():
    """The live demo bug can be replayed: one reply per recorded call and the recorded token total."""
    for system in ("single", "baseline", "improved"):
        cell = BUNDLE / system / "400000" / "django__django-11532"
        events = [json.loads(line) for line in (cell / "trace.jsonl").read_text().splitlines()]
        replies = responses(events)
        assert len(replies) == sum(e["kind"] == "llm_response" for e in events)
        assert sum(r.input_tokens + r.output_tokens for r in replies) == json.loads((cell / "result.json").read_text())["tokens"]
