"""Scripted, zero-cost runs on a tiny repository for tests and demo rehearsal."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .budget import Ledger
from .config import SYSTEMS, RunConfig
from .llm import FakeLLM, LLMResponse, ToolCall, call
from .sandbox import SCRATCH, LocalSandbox
from .systems import run_system
from .trace import Trace

ISSUE = {"instance_id": "sample__calc-1", "problem_statement": "add(2, 3) returns -1 instead of 5."}
TEST = f'"{sys.executable}" test_calc.py'
FIX = call("edit_file", path="calc.py", old_text="return a - b", new_text="return a + b")
HANDOFF = json.dumps({"root_cause": "add subtracts", "relevant_files": ["calc.py"],
                      "tests_run": [], "observed_failures": []})
ARCH_CASE = json.dumps({"root_cause": "add subtracts instead of adding", "relevant_files": ["calc.py"],
                        "findings": [{"file": "calc.py", "note": "returns a - b"}]})
REPRO = call("edit_file", path=f"{SCRATCH}/repro.py", old_text="",
             new_text="from calc import add\nassert add(2, 3) == 5\nprint('fixed')\n")
RUN_REPRO = call("run_command", command=f'PYTHONPATH=. "{sys.executable}" {SCRATCH}/repro.py')
PASS = LLMResponse(tool_calls=[ToolCall("finish", {"summary": HANDOFF, "passed": True})])


def make_repo(path) -> Path:
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    (path / "calc.py").write_text("def add(a, b):\n    return a - b\n")
    (path / "test_calc.py").write_text("from calc import add\nassert add(2, 3) == 5\nprint('ok')\n")
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    return path


def script(system: str) -> list:
    if system == "single":
        return [call("search", pattern="def add"), call("read_file", path="calc.py"), FIX,
                call("run_command", command=TEST), call("finish", summary="fixed add")]
    flags = SYSTEMS[system]
    verify = [REPRO, RUN_REPRO] if flags.escalate else [call("run_command", command=TEST)]
    return [call("read_file", path="calc.py"), call("finish", summary=ARCH_CASE if flags.case_file else HANDOFF),
            call("read_file", path="calc.py"), FIX, call("finish", summary=HANDOFF), *verify, PASS]


def run_sample(out_dir, systems=("single", "baseline", "improved"), budget=20_000, delay: float = 0.0) -> list:
    results = []
    for system in systems:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            sandbox = LocalSandbox(make_repo(tmp))
            cfg = RunConfig(system, budget, "scripted")
            cell = Path(out_dir) / system / str(budget) / ISSUE["instance_id"]
            trace = Trace(cell / "trace.jsonl")
            result = run_system(cfg, ISSUE, FakeLLM(script(system), delay), sandbox, trace, Ledger(budget, cfg.max_steps))
            trace.close()
            (cell / "result.json").write_text(json.dumps(result, indent=2))
            results.append(result)
    return results
