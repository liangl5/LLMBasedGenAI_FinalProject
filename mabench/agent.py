"""The agent loop shared by every role in every system."""
from dataclasses import dataclass, field

from .tools import REFUSED, TOOL_SCHEMAS, execute_tool, is_scratch, truncate

KEEP_RECENT_MESSAGES = 8
NUDGE = "Continue by calling a tool. Call finish when your turn is done."
BUDGET_NOTE = "\n\n[budget] This run has used {used} of {limit} tokens; {remaining} remain. Plan your work to fit."
COMPACT_PROMPT = "Summarize this work log: root-cause beliefs, files inspected, edits, test results, next steps.\n"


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
    command_results: list = field(default_factory=list)   # {"command", "exit", "tail"} per run_command


def command_result(command: str, output: str) -> dict:
    """Parse the `exit code N` header written by the run_command tool and keep the end of the output."""
    first, _, rest = output.partition("\n")
    try:
        code = int(first.removeprefix("exit code ").strip())
    except ValueError:
        code = None
    tail = "\n".join(rest.splitlines()[-30:])[-1500:]
    return {"command": command, "exit": code, "tail": tail}


def _chars(messages) -> int:
    return sum(len(m.get("content") or "") for m in messages)


def _with_budget(ctx, messages):
    """Every system sees the same budget line, so budget awareness is not a team-only advantage."""
    note = BUDGET_NOTE.format(used=ctx.ledger.used, limit=ctx.ledger.limit, remaining=ctx.ledger.remaining)
    return [{**messages[0], "content": messages[0]["content"] + note}] + messages[1:]


def _complete(ctx, role, messages):
    sent = _with_budget(ctx, messages)
    chars = _chars(sent)
    allowed = ctx.ledger.reserve(chars)
    ctx.trace.emit("llm_request", role, context_chars=chars)
    r = ctx.llm.complete(sent, TOOL_SCHEMAS, min(allowed, ctx.cfg.max_output_tokens), ctx.cfg.temperature)
    ctx.ledger.charge(role, r.input_tokens, r.output_tokens)
    ctx.trace.emit("llm_response", role, input_tokens=r.input_tokens, output_tokens=r.output_tokens,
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


def run_agent(ctx: Context, role: str, system: str, task: str, use_compaction: bool = False) -> AgentResult:
    messages = [{"role": "system", "content": system}, {"role": "user", "content": task}]
    result = AgentResult()
    while True:
        if use_compaction:
            messages = compact(ctx, role, messages)
        r = _complete(ctx, role, messages)
        messages.append({"role": "assistant", "content": r.text, "tool_calls": r.tool_calls, "raw": r.raw})
        if not r.tool_calls:
            messages.append({"role": "user", "content": NUDGE})
            continue
        for c in r.tool_calls:
            if c.name == "finish":
                result.summary = str(c.args.get("summary", ""))
                result.passed = c.args.get("passed") is True
                ctx.trace.emit("finish", role, summary=truncate(result.summary, 2000), passed=result.passed)
                return result
            output = execute_tool(ctx.sandbox, c.name, c.args, role)
            ok = not output.startswith("ERROR")
            if output.startswith(REFUSED):
                ctx.trace.emit("tool_refused", role, tool=c.name, path=truncate(str(c.args.get("path")), 300))
            if c.name == "edit_file" and ok and not is_scratch(c.args.get("path", "")):
                result.edited.append(c.args.get("path"))
            if c.name == "read_file" and ok:
                result.reads.append(c.args.get("path"))
            if c.name == "run_command":
                result.commands.append(c.args.get("command"))
                if ok:
                    result.command_results.append(command_result(str(c.args.get("command")), output))
            ctx.trace.emit("tool", role, tool=c.name, args={k: truncate(str(v), 300) for k, v in c.args.items()},
                           ok=ok, output_chars=len(output), output=truncate(output, 500))
            messages.append({"role": "tool", "name": c.name, "id": c.id, "content": output})
