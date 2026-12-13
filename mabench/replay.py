"""Live replay: run the real framework again on a real SWE-bench issue, with the model's replies read from a recorded run.

The framework code (budget ledger, role shares, handoffs, case file, locks, tools) runs for real, in the issue's
official Docker image, so every file read, edit and test command happens now. Only the model is replaced: each call
returns the reply and the token counts the model gave in the recorded run. Nothing is sent to a model and nothing
is paid. The patch it produces can then be scored with the official harness (`Grade` in mabench.demo).

    python -m mabench.replay demo/runs django__django-11532 --out results/live_replay
"""
import argparse
import ast
import json
import time
from pathlib import Path

from .budget import Ledger
from .config import RunConfig
from .llm import LLMResponse, ToolCall
from .run import image_name
from .trace import Trace

REPO = Path(__file__).resolve().parent.parent
MANIFEST = REPO / "data" / "manifest.json"
LIVE_PREFIX = "live__"   # live runs are stored as live__<instance> so they never hide the recorded run
OMITTED = "chars omitted]"


def _args(raw) -> dict:
    """Traces store tool arguments as a dict or as its Python repr, with values written as strings."""
    return dict(raw) if isinstance(raw, dict) else ast.literal_eval(raw)


def _bool(value) -> bool:
    return value is True or str(value).lower() == "true"


def responses(events: list) -> list:
    """One reply per recorded model call, with its token counts, in order.

    The events between a model reply and the next request say what the reply asked for: a `tool` event (also
    written when the framework refused the call) or a `finish` the model called. A reply with neither was text only
    (the model ran out of output tokens), and is replayed as text. Forced `finish` events come from the framework.
    """
    replies, current = [], None
    for e in events:
        if e["kind"] == "llm_response":
            current = LLMResponse(e.get("text") or "", [], int(e["input_tokens"]), int(e["output_tokens"]),
                                  cached_tokens=int(e.get("cached_tokens") or 0))
            replies.append(current)
        elif e["kind"] == "llm_request":
            current = None
        elif current is not None and not current.tool_calls:
            if e["kind"] == "tool":
                current.tool_calls.append(ToolCall(e["tool"], _args(e["args"])))
            elif e["kind"] == "finish" and not _bool(e.get("forced")):
                current.tool_calls.append(ToolCall("finish", {"summary": e["summary"], "passed": _bool(e.get("passed"))}))
    _repair_scratch([r.tool_calls[0] for r in replies if r.tool_calls], events)
    return replies


def _repair_scratch(calls: list, events: list) -> None:
    """The trace shortens arguments over 300 characters. That only ever hit scratch files (never source edits,
    which are checked here). When an agent later printed the scratch file with `cat`, its full text is recovered from
    that output: the first write creates the final file, and later shortened edits of it become no-op edits."""
    shown = {}
    for e in events:
        cmd = str(_args(e["args"]).get("command", "")) if e["kind"] == "tool" else ""
        out = e.get("output") or ""
        complete = int(e.get("output_chars") or 10 ** 9) == len(out)  # the trace keeps 500 characters of output
        if cmd.startswith("cat ") and complete and out.startswith("exit code 0\n"):
            shown[cmd[4:].strip()] = out.split("\n", 1)[1]
    created = set()
    for c in calls:
        if c.name != "edit_file" or not any(OMITTED in str(v) for v in c.args.values()):
            continue
        path = str(c.args.get("path", ""))
        if not path.startswith(".mabench_scratch/"):
            raise ValueError(f"a source edit of {path} was shortened in the trace; cannot replay it")
        text = shown.get(path)
        if text is None:
            continue  # unrecoverable scratch text: the edit runs as recorded and fails, as a scratch error
        if path not in created:
            c.args = {"path": path, "old_text": "", "new_text": text}
            created.add(path)
        else:
            first = text.splitlines(keepends=True)[0]
            c.args = {"path": path, "old_text": first, "new_text": first}


class ReplayLLM:
    """Returns the recorded replies in order; `delay` slows each call so the run can be followed on screen."""

    def __init__(self, replies: list, delay: float = 0.0):
        self.replies, self.calls, self.delay = list(replies), 0, delay

    def complete(self, messages, tools, max_output_tokens, temperature):
        if self.delay:
            time.sleep(self.delay)
        if self.calls >= len(self.replies):
            raise RuntimeError("the recorded run has no more model replies")
        r = self.replies[self.calls]
        self.calls += 1
        return r


def problem(instance: str) -> str:
    for split in json.loads(MANIFEST.read_text()).values():
        for item in split:
            if item["instance_id"] == instance:
                return item["problem_statement"]
    raise KeyError(instance)


def replay(recorded_trace, instance: str, system: str, budget: int, out_dir, sandbox=None, delay: float = 0.0,
           problem_statement: str | None = None) -> dict:
    """Run `system` again on `instance` and write trace.jsonl and result.json under out_dir/system/budget/live__<instance>."""
    from .systems import run_system  # needs the full install (langgraph)

    events = [json.loads(line) for line in Path(recorded_trace).read_text(encoding="utf-8").splitlines() if line]
    llm = ReplayLLM(responses(events), delay)
    if sandbox is None:
        from .sandbox import DockerSandbox
        sandbox = DockerSandbox(image_name(instance))
    cfg = RunConfig(system, budget, "replay of recorded Gemini 3.8 Flash replies")
    cell = Path(out_dir) / system / str(budget) / f"{LIVE_PREFIX}{instance}"
    trace = Trace(cell / "trace.jsonl")
    try:
        result = run_system(cfg, {"instance_id": instance, "problem_statement": problem_statement or problem(instance)}, llm, sandbox,
                            trace, Ledger(budget, cfg.max_steps or 10 ** 6))
    finally:
        trace.close()
        sandbox.close()
    result["replayed_calls"] = llm.calls
    (cell / "result.json").write_text(json.dumps(result, indent=2))
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("recorded", help="results folder with the recorded runs, e.g. demo/runs")
    p.add_argument("instance")
    p.add_argument("--systems", nargs="+", default=["single", "baseline", "improved"])
    p.add_argument("--budget", type=int, default=400_000)
    p.add_argument("--out", default="results/live_replay")
    p.add_argument("--delay", type=float, default=0.0)
    a = p.parse_args()
    for system in a.systems:
        t = time.time()
        r = replay(Path(a.recorded) / system / str(a.budget) / a.instance / "trace.jsonl", a.instance, system,
                   a.budget, a.out, delay=a.delay)
        print(system, r["stop"], r["tokens"], f"{len(r['patch'])} patch chars", f"{time.time() - t:.0f}s")


if __name__ == "__main__":
    main()
