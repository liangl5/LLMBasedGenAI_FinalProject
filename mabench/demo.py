"""Demo viewer: replays recorded runs side by side on a shared token clock, and follows runs live.

    python -m mabench.demo                      # the recorded test runs bundled in demo/runs
    python -m mabench.demo results/final        # every run of the merged experiment
    python -m mabench.demo --export results/final --out demo/runs   # rebuild the bundle

The page reads only files on disk: traces (`trace.jsonl`), results (`result.json`) and the official harness
verdicts (`resolved.json`). Nothing is hard-coded. "Run live" runs the real framework again now on a real SWE-bench
issue (django-11532) in its official Docker image, with the model's replies taken from the recorded run
(mabench.replay; no model calls, no cost). The "Check with official tests" button runs the official SWE-bench
harness now on a recorded patch (needs `pip install -e .[eval]`, Docker and the issue's image). The "Run live" button starts the real framework on a tiny
scripted repository (no model calls, no cost); runs started by `python -m mabench.run --exp results/live` with
real model calls are followed live in the same way when that folder is passed to the viewer.
"""
import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, urlparse

PAGE = Path(__file__).with_name("demo.html")
REPO = Path(__file__).resolve().parent.parent
BUNDLE = REPO / "demo" / "runs"
MANIFEST = REPO / "data" / "manifest.json"
SHOWCASE = REPO / "demo" / "showcase.json"
LIVE_DELAY_S = 1.2       # scripted sample: seconds per model call
REPLAY_DELAY_S = 0.3     # live replay of a real issue: seconds per model call, so it can be followed on screen
LIVE_INSTANCE, LIVE_BUDGET = "django__django-11532", 400_000
DATASET = "SWE-bench/SWE-bench_Verified"   # same as mabench.evaluate
RESULT_KEYS = ("instance_id", "stop", "tokens", "by_role", "patch", "tool_calls", "latency_s", "git_commit", "model")


def _roots(roots) -> list:
    return [Path(r) for r in (roots if isinstance(roots, (list, tuple)) else [roots])]


def _index(roots) -> dict:
    """(system, budget, instance) -> run folder. The first root that has a run wins."""
    found = {}
    for root in _roots(roots):
        for t in sorted(root.glob("*/*/*/trace.jsonl")):
            found.setdefault((t.parts[-4], t.parts[-3], t.parts[-2]), t.parent)
    return found


def list_runs(roots) -> list:
    runs = [{"system": s, "budget": b, "instance": i} for s, b, i in _index(roots)]
    return sorted(runs, key=lambda r: (r["instance"], int(r["budget"]) if r["budget"].isdigit() else 0, r["system"]))


def read_trace(roots, system: str, budget: str, instance: str) -> list:
    """Only runs found by listing are served, so request values can't reach other paths."""
    cell = _index(roots).get((system, budget, instance))
    if cell is None:
        raise KeyError("unknown run")
    events = []
    for line in (cell / "trace.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:  # the writer may be mid-line during a live run
            break
    return events


def _resolved(roots) -> dict:
    out = {}
    for root in _roots(roots):
        f = root / "resolved.json"
        if f.exists():
            for label, ids in json.loads(f.read_text()).items():
                out.setdefault(label, set()).update(ids)
    return out


def read_run(roots, system: str, budget: str, instance: str) -> dict:
    """Trace, result and official verdict of one run. `resolved` is None when the run was never scored."""
    events = read_trace(roots, system, budget, instance)
    result_file = _index(roots)[(system, budget, instance)] / "result.json"
    result = None
    if result_file.exists():
        r = json.loads(result_file.read_text())
        result = {k: r.get(k) for k in RESULT_KEYS}
    scored = _resolved(roots).get(f"{system}__{budget}")
    if instance.startswith("live__"):  # a live run is scored only by the check button
        scored = None
    return {"events": events, "result": result, "resolved": None if scored is None else instance in scored}


def overview(roots) -> dict:
    """Issue descriptions and the resolved count per system and budget, computed from the result files."""
    resolved, cells = _resolved(roots), {}
    for root in _roots(roots):
        for f in root.glob("*/*/*/result.json"):
            r = json.loads(f.read_text())
            cells.setdefault((r["system"], str(r["budget"])), {})[r["instance_id"]] = r["tokens"]
    totals = []
    for (system, budget), runs in sorted(cells.items()):
        scored = resolved.get(f"{system}__{budget}")
        totals.append({"system": system, "budget": budget, "n": len(runs), "median_tokens": median(runs.values()),
                       "resolved": None if scored is None else len(scored & runs.keys())})
    issues = {}
    if MANIFEST.exists():
        for split in json.loads(MANIFEST.read_text()).values():
            for item in split:
                issues[item["instance_id"]] = {"category": item.get("category"),
                                               "problem": item.get("problem_statement", "")[:600]}
    showcase = json.loads(SHOWCASE.read_text()) if SHOWCASE.exists() else []
    return {"totals": totals, "issues": issues, "showcase": showcase}


def export(source, out, instances) -> dict:
    """Copy what the demo needs from a merged experiment: every result, the verdicts, and the traces of `instances`."""
    source, out = Path(source), Path(out)
    copied = {"results": 0, "traces": 0}
    for f in source.glob("*/*/*/result.json"):
        cell = out / f.parent.relative_to(source)
        cell.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, cell / "result.json")
        copied["results"] += 1
        if f.parent.name in instances and (f.parent / "trace.jsonl").exists():
            shutil.copy2(f.parent / "trace.jsonl", cell / "trace.jsonl")
            copied["traces"] += 1
    shutil.copy2(source / "resolved.json", out / "resolved.json")
    return copied


def replay_live(folder, systems=("single", "baseline", "improved")):
    """Run the three systems again on LIVE_INSTANCE, one thread each; returns the threads and an error list."""
    from .replay import replay  # needs the full install (langgraph)
    from .run import image_name

    image = image_name(LIVE_INSTANCE)
    probe = subprocess.run(["docker", "image", "inspect", image], capture_output=True)
    if probe.returncode:
        raise RuntimeError(f"Run live needs Docker running and the image {image} (see docs/demo_script.md)")

    def one(system, errors):
        try:
            replay(BUNDLE / system / str(LIVE_BUDGET) / LIVE_INSTANCE / "trace.jsonl", LIVE_INSTANCE, system,
                   LIVE_BUDGET, folder, delay=REPLAY_DELAY_S)
        except Exception as e:  # shown in the page instead of crashing the server
            errors.append(f"{system}: {e}")
    return one, systems


def sample_live(folder, systems=("single", "baseline", "improved")):
    """The tiny scripted bug: no Docker needed (used by the tests and as a fallback)."""
    from .sample import run_sample

    def one(system, errors):
        try:
            run_sample(folder, systems=(system,), delay=LIVE_DELAY_S)
        except Exception as e:
            errors.append(f"{system}: {e}")
    return one, systems


class Live:
    """Runs the real framework in the background, one thread per system, writing traces the page follows."""

    def __init__(self, folder, runner=replay_live):
        self.folder, self.runner, self.threads, self.errors = Path(folder), runner, [], []

    @property
    def error(self):
        return "; ".join(self.errors) or None

    def running(self) -> bool:
        return any(t.is_alive() for t in self.threads)

    def start(self) -> bool:
        if self.running():
            return False
        self.errors = []
        try:
            one, systems = self.runner(self.folder)
        except ImportError as e:
            self.errors = [f"live runs need the full install (pip install -e .): {e}"]
            raise RuntimeError(self.error) from e
        except RuntimeError as e:
            self.errors = [str(e)]
            raise
        shutil.rmtree(self.folder, ignore_errors=True)
        self.threads = [threading.Thread(target=one, args=(s, self.errors), daemon=True) for s in systems]
        for t in self.threads:
            t.start()
        return True


class Grade:
    """Runs the official SWE-bench harness on one recorded patch in the background and keeps its log for the page."""

    def __init__(self, folder):
        self.folder, self.proc, self.state = Path(folder).resolve(), None, {"running": False}

    def running(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, roots, system: str, budget: str, instance: str) -> bool:
        if self.running():
            return False
        run = read_run(roots, system, budget, instance)  # KeyError for unknown runs
        patch = (run["result"] or {}).get("patch") or ""
        instance = (run["result"] or {}).get("instance_id") or instance  # a live run's folder is live__<instance>
        if not patch.strip():
            raise ValueError("this run has an empty patch, so there is nothing to check")
        if importlib.util.find_spec("swebench") is None:
            raise RuntimeError("the official check needs the SWE-bench harness: pip install -e .[eval]")
        label, run_id = f"{system}__{budget}", f"demo_{int(time.time())}"
        self.folder.mkdir(parents=True, exist_ok=True)
        preds = self.folder / f"{run_id}.jsonl"
        preds.write_text(json.dumps({"instance_id": instance, "model_name_or_path": label, "model_patch": patch}) + "\n")
        log_dir = self.folder / "logs" / "run_evaluation" / run_id / label / instance
        self.state = {"running": True, "system": system, "budget": budget, "instance": instance, "run_id": run_id,
                      "started": time.time(), "lines": [], "report": None, "error": None}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "swebench.harness.run_evaluation", "--dataset_name", DATASET, "--split", "test",
             "--predictions_path", str(preds), "--instance_ids", instance, "--max_workers", "1", "--run_id", run_id],
            cwd=self.folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
        threading.Thread(target=self._follow, args=(self.proc, log_dir, instance), daemon=True).start()
        return True

    def _follow(self, proc, log_dir, instance):
        state = self.state
        for line in proc.stdout:
            line = line.rstrip()
            if line and "Warning" not in line and "warnings.warn" not in line:
                state["lines"] = (state["lines"] + [line[-200:]])[-40:]
        proc.wait()
        report = log_dir / "report.json"
        if report.exists():
            r = json.loads(report.read_text()).get(instance, {})
            tests = r.get("tests_status", {})
            state["report"] = {"resolved": bool(r.get("resolved")),
                               **{k: {"pass": len(v.get("success", [])), "fail": len(v.get("failure", [])),
                                      "failed": v.get("failure", [])[:5]}
                                  for k, v in tests.items() if k in ("FAIL_TO_PASS", "PASS_TO_PASS")}}
        else:
            state["error"] = f"the harness wrote no report (exit code {proc.returncode})"
        state["seconds"] = round(time.time() - state["started"])
        state["running"] = False

    def status(self) -> dict:
        s = dict(self.state)
        if s.get("running"):
            s["seconds"] = round(time.time() - s["started"])
        if s.get("run_id"):
            log = self.folder / "logs" / "run_evaluation" / s["run_id"] / f"{s['system']}__{s['budget']}" / s["instance"] / "run_instance.log"
            if log.exists():  # the per-issue log shows the container, patch and test steps as they happen
                s["steps"] = [step for l in log.read_text(errors="replace").splitlines() if " - INFO - " in l
                              for step in [_plain_step(l.split(" - INFO - ", 1)[1])] if step]
        return s


STEPS = (("Creating container", "Starting the official Docker image of this issue"),
         ("Applied Patch", "Patch applied to the Django source"),
         ("Eval script", "Running the official tests"),
         ("Test runtime:", None),
         ("Grading answer", "Comparing the results with the tests the bug must fix and the tests that must keep passing"),
         ("removed successfully", "Container removed"))


def _plain_step(line: str):
    """Harness log line -> short sentence for the audience, or None to hide it."""
    for key, text in STEPS:
        if key in line:
            return text or "Tests finished in " + line.split("Test runtime:", 1)[1].strip()
    return None


def handler(roots, live: Live | None = None, grade: Grade | None = None):
    roots = _roots(roots) + ([live.folder] if live else [])

    class Handler(BaseHTTPRequestHandler):
        def _send(self, code, body, content_type="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/":
                self._send(200, PAGE.read_bytes(), "text/html; charset=utf-8")
            elif url.path == "/api/runs":
                self._send(200, list_runs(roots))
            elif url.path == "/api/overview":
                self._send(200, {**overview(roots), "live": live is not None, "grade": grade is not None})
            elif url.path in ("/api/run", "/api/trace"):
                try:
                    run = read_run(roots, q["system"], q["budget"], q["instance"])
                    self._send(200, run if url.path == "/api/run" else run["events"])
                except KeyError:
                    self._send(404, {"error": "unknown run"})
            elif url.path == "/api/live":
                self._send(200, {"running": bool(live and live.running()), "error": live and live.error})
            elif url.path == "/api/grade":
                self._send(200, grade.status() if grade else {"running": False})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path == "/api/live" and live is not None:
                try:
                    self._send(200, {"started": live.start()})
                except RuntimeError as e:
                    self._send(503, {"error": str(e)})
            elif url.path == "/api/grade" and grade is not None:
                try:
                    self._send(200, {"started": grade.start(roots, q["system"], q["budget"], q["instance"])})
                except KeyError:
                    self._send(404, {"error": "unknown run"})
                except (ValueError, RuntimeError) as e:
                    self._send(503, {"error": str(e)})
            else:
                self._send(404, {"error": "not found"})

        def log_message(self, *args):
            pass

    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("exp", nargs="*", help=f"results folders to show (default: {BUNDLE.relative_to(REPO)})")
    p.add_argument("--live-dir", default="results/live_demo", help="where the Run live button writes its runs")
    p.add_argument("--live-sample", action="store_true", help="Run live uses the tiny scripted bug (no Docker needed)")
    p.add_argument("--grade-dir", default="results/demo_grading", help="where the official check writes its logs")
    p.add_argument("--sample", action="store_true", help="first create scripted zero-cost runs in the first folder")
    p.add_argument("--export", metavar="MERGED", help="rebuild the demo bundle from a merged results folder and exit")
    p.add_argument("--out", default=str(BUNDLE), help="bundle folder for --export")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args()
    if a.export:
        ids = [s["instance"] for s in json.loads(SHOWCASE.read_text())]
        print(export(a.export, a.out, set(ids)))
        return
    roots = a.exp or [str(BUNDLE)]
    if a.sample:
        from .sample import run_sample
        run_sample(roots[0])
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(roots, Live(a.live_dir, sample_live if a.live_sample else replay_live), Grade(a.grade_dir)))
    print(f"demo at http://127.0.0.1:{a.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()


if __name__ == "__main__":
    main()
