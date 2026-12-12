"""The agent loop shared by every role in every system."""
from dataclasses import dataclass, field

from .sandbox import repo_path
from .tools import REFUSED, TOOL_SCHEMAS, execute_tool, is_evidence, is_scratch, truncate

KEEP_RECENT_MESSAGES = 8
NUDGE = "Continue by calling a tool. Call finish when your turn is done."
BUDGET_NOTE = "\n\n[budget] This run has used {used} of {limit} tokens; {remaining} remain. Plan your work to fit."
COMPACT_PROMPT = "Summarize this work log: root-cause beliefs, files inspected, edits, test results, next steps.\n"
MASKED = "[output omitted to save budget: {note}. Call the tool again if you need it.]"
WRAP_UP = ("\n\n[handoff] Your role's share of the team budget is used up. Call finish now with your best current"
           " conclusions so the next team member can continue.")
EDIT_NOW = ("\n\n[progress] You have used {pct}% of your budget share without changing any source file. The"
            " case file and the code excerpts already point to the code to change. From now until you edit a source"
            " file, search and run_command are disabled and read_file works only for files you have already read or"
            " that the excerpts show: {files}. Make your best edit to the source now with edit_file; after the first"
            " edit all tools work again, so you can run the most relevant tests.")
EDIT_LOCKED = (REFUSED + ": edit checkpoint. Until you edit a source file you may only call edit_file, finish, or"
               " read_file on {files}.")
NOOP_EDIT = (REFUSED + ": edit checkpoint. old_text and new_text are identical, so this edit changes nothing and does not"
             " count as a source edit. Change the code.")
VERDICT_NOW = ("\n\n[verdict] You have used {pct}% of your budget share. From now on the framework allows only"
               " finish and run_command for test runs (runtests.py, pytest) or for running a script that already"
               " exists under the scratch directory; reading, searching and writing files are disabled. If you have not"
               " run the most relevant existing tests, run them now. Then call finish with passed set, and if the fix is"
               " not right, state the concrete problem for the Coder (file, function, failing output).")
VERDICT_LOCKED = (REFUSED + ": verdict checkpoint. Only finish and test or script runs are allowed now; call finish"
                  " with your verdict.")
FORCED = ("[Forced handoff: the {role} used its budget share without calling finish.]\n"
          "Last notes: {notes}\nFiles read: {reads}\nCommands run: {commands}")


@dataclass
class Context:
    cfg: object
    llm: object
    sandbox: object
    ledger: object
    trace: object


@dataclass
class AgentResult:
    summary: str = ""
    passed: bool = False
    edited: list = field(default_factory=list)
    commands: list = field(default_factory=list)
    reads: list = field(default_factory=list)             # files opened with read_file
    read_ranges: list = field(default_factory=list)       # (path, start_line) of each successful read_file
    command_results: list = field(default_factory=list)   # {"command", "exit", "tail"} per run_command
    forced: bool = False                                  # handoff: turn ended by the framework, not by finish


def command_result(command: str, output: str) -> dict:
    """Parse the `exit code N` header written by the run_command tool and keep the end of the output."""
    first, _, rest = output.partition("\n")
    try:
        code = int(first.removeprefix("exit code ").strip())
    except ValueError:
        code = None
    tail = "\n".join(rest.splitlines()[-30:])[-1500:]
    return {"command": command, "exit": code, "tail": tail}


def tool_note(name: str, args: dict, output: str) -> str:
    """One line that says what an old tool call did, so the model knows it happened without paying for its output."""
    shown = ", ".join(f"{k}={truncate(str(v), 80)}" for k, v in args.items())
    return f"{name}({shown}) returned {len(output)} chars"


def mask_old_outputs(messages, keep: int):
    """Keep the last `keep` tool outputs in full and shrink older ones, so context stops growing with every step.

    Applied identically to every role in every system; the stored history is never modified.
    """
    tool_idx = [i for i, m in enumerate(messages) if m["role"] == "tool"]
    old = set(tool_idx[:-keep] if keep > 0 else tool_idx)
    if not old:
        return messages
    return [{**m, "content": MASKED.format(note=m.get("note", m["name"]))} if i in old else m
            for i, m in enumerate(messages)]


def _chars(messages) -> int:
    return sum(len(m.get("content") or "") for m in messages)


def _with_budget(ctx, messages):
    """Every system sees the same budget line, so budget awareness is not a team-only advantage.

    The line goes at the end of the newest message: everything before it stays byte-identical between calls, which
    is what Gemini's prompt cache needs.
    """
    note = BUDGET_NOTE.format(used=ctx.ledger.used, limit=ctx.ledger.limit, remaining=ctx.ledger.remaining)
    last = messages[-1]
    return messages[:-1] + [{**last, "content": (last.get("content") or "") + note}]


def _complete(ctx, role, messages):
    sent = _with_budget(ctx, messages)
    chars = _chars(sent)
    allowed = ctx.ledger.reserve(chars)
    ctx.trace.emit("llm_request", role, context_chars=chars)
    r = ctx.llm.complete(sent, TOOL_SCHEMAS, min(allowed, ctx.cfg.max_output_tokens), ctx.cfg.temperature)
    ctx.ledger.charge(role, r.input_tokens, r.output_tokens, r.cached_tokens)
    ctx.trace.emit("llm_response", role, input_tokens=r.input_tokens, output_tokens=r.output_tokens,
                   cached_tokens=r.cached_tokens,
                   used=ctx.ledger.used, budget=ctx.ledger.limit, text=truncate(r.text, 1000))
    return r


def compact(ctx, role, messages):
    """Summarize older turns; the summary call is charged like any other."""
    if _chars(messages) < ctx.cfg.compact_at_chars or len(messages) <= KEEP_RECENT_MESSAGES + 2:
        return messages
    cut = len(messages) - KEEP_RECENT_MESSAGES
    while cut < len(messages) and messages[cut]["role"] != "assistant":  # never orphan a tool result
        cut += 1
    if cut <= 2 or cut >= len(messages):
        return messages
    old = "\n".join(f"{m['role']}: {truncate(m.get('content') or '', 2000)}" for m in messages[2:cut])
    request = [messages[0], {"role": "user", "content": COMPACT_PROMPT + old}]
    summary = _complete(ctx, role, request).text
    ctx.trace.emit("compaction", role, before_chars=_chars(messages))
    return messages[:2] + [{"role": "user", "content": f"Summary of earlier work:\n{summary}"}] + messages[cut:]


def _norm(path) -> str | None:
    try:
        return repo_path(str(path))
    except ValueError:
        return None


def _locked_out(name: str, args: dict, readable: set) -> bool:
    """Edit lock: after the checkpoint and before the first source edit, investigation tools are refused."""
    if name in ("edit_file", "finish"):
        return False
    return not (name == "read_file" and _norm(args.get("path", "")) in readable)


def _forced_summary(role, result, last_text) -> str:
    return FORCED.format(role=role, notes=truncate(last_text or "none", 1500),
                         reads=", ".join(dict.fromkeys(map(str, result.reads))) or "none",
                         commands="; ".join(truncate(str(c), 120) for c in result.commands[-5:]) or "none")


def run_agent(ctx: Context, role: str, system: str, task: str, use_compaction: bool = False,
              turn_limit: int | None = None, edit_by: int | None = None, edit_files=(),
              verdict_by: int | None = None) -> AgentResult:
    """`turn_limit` (handoff improvement only): tokens this turn may use. When reached, the agent is asked once to
    finish; if its next reply still does not finish, the framework ends the turn with a summary of what it did.

    `edit_by` (edit checkpoint only): after this many tokens without a source edit the agent is told to edit now, and
    until its first source edit the framework refuses search, run_command and reads of files outside `edit_files`
    (the anchored files) and the files it already read in this turn.

    `verdict_by` (B, Tester only): after this many tokens the agent is told to give its verdict, and from then on the
    framework allows only finish and test or script runs, so the turn ends with a verdict instead of a forced handoff."""
    messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    result = AgentResult()
    start, warned, last_text, nudged, verdict_due = ctx.ledger.used, False, "", False, False
    while True:
        spent = ctx.ledger.used - start
        if edit_by is not None and not nudged and not result.edited and spent >= edit_by:
            nudged = True
            readable = {p for p in map(_norm, [*edit_files, *result.reads]) if p}
            shown = ", ".join(sorted(readable)) or "none"
            pct = round(100 * spent / turn_limit) if turn_limit else round(100 * spent / max(edit_by, 1))
            ctx.trace.emit("edit_nudge", role, used=spent, at=edit_by, readable=sorted(readable))
            messages[-1] = {**messages[-1], "content": (messages[-1].get("content") or "")
                            + EDIT_NOW.format(pct=pct, files=shown)}
        if verdict_by is not None and not verdict_due and spent >= verdict_by:
            verdict_due = True
            pct = round(100 * spent / turn_limit) if turn_limit else round(100 * spent / max(verdict_by, 1))
            ctx.trace.emit("verdict_nudge", role, used=spent, at=verdict_by)
            messages[-1] = {**messages[-1], "content": (messages[-1].get("content") or "") + VERDICT_NOW.format(pct=pct)}
        if turn_limit is not None and ctx.ledger.used - start >= turn_limit:
            if warned:
                result.summary, result.forced = _forced_summary(role, result, last_text), True
                ctx.trace.emit("forced_handoff", role, used=ctx.ledger.used - start, limit=turn_limit)
                ctx.trace.emit("finish", role, summary=truncate(result.summary, 2000), passed=False, forced=True)
                return result
            warned = True
            ctx.trace.emit("wrap_up", role, used=ctx.ledger.used - start, limit=turn_limit)
            messages[-1] = {**messages[-1], "content": (messages[-1].get("content") or "") + WRAP_UP}
        if use_compaction:
            messages = compact(ctx, role, messages)
        r = _complete(ctx, role, mask_old_outputs(messages, ctx.cfg.keep_tool_outputs))
        messages.append({"role": "assistant", "content": r.text, "tool_calls": r.tool_calls, "raw": r.raw})
        last_text = r.text or last_text
        if not r.tool_calls:
            messages.append({"role": "user", "content": NUDGE})
            continue
        for c in r.tool_calls:
            if c.name == "finish":
                result.summary = str(c.args.get("summary", ""))
                result.passed = c.args.get("passed") is True
                ctx.trace.emit("finish", role, summary=truncate(result.summary, 2000), passed=result.passed)
                return result
            # Only the edit checkpoint treats an identical old_text/new_text as no edit (Coders used it to lift the lock);
            # other systems keep the pilot behavior.
            noop = edit_by is not None and c.name == "edit_file" and c.args.get("old_text") == c.args.get("new_text")
            if nudged and not result.edited and noop:
                output = NOOP_EDIT
                ctx.trace.emit("edit_lock_refused", role, tool=c.name, args=truncate(str(c.args), 300), noop=True)
            elif nudged and not result.edited and _locked_out(c.name, c.args, readable):
                output = EDIT_LOCKED.format(files=shown)
                ctx.trace.emit("edit_lock_refused", role, tool=c.name, args=truncate(str(c.args), 300))
            elif verdict_due and not (c.name == "run_command" and is_evidence(c.args.get("command", ""))):
                output = VERDICT_LOCKED
                ctx.trace.emit("verdict_lock_refused", role, tool=c.name, args=truncate(str(c.args), 300))
            else:
                output = execute_tool(ctx.sandbox, c.name, c.args, role)
                if output.startswith(REFUSED):
                    ctx.trace.emit("tool_refused", role, tool=c.name, path=truncate(str(c.args.get("path")), 300))
            ok = not output.startswith("ERROR")
            if c.name == "edit_file" and ok and not noop and not is_scratch(c.args.get("path", "")):
                result.edited.append(c.args.get("path"))
            if c.name == "read_file" and ok:
                result.reads.append(c.args.get("path"))
                result.read_ranges.append((c.args.get("path"), c.args.get("start_line") or 1))
            if c.name == "run_command":
                result.commands.append(c.args.get("command"))
                if ok:
                    result.command_results.append(command_result(str(c.args.get("command")), output))
            ctx.trace.emit("tool", role, tool=c.name, args={k: truncate(str(v), 300) for k, v in c.args.items()},
                           ok=ok, output_chars=len(output), output=truncate(output, 500))
            messages.append({"role": "tool", "name": c.name, "id": c.id, "content": output,
                             "note": tool_note(c.name, c.args, output)})
