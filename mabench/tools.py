"""The one toolset every agent in every system receives."""
import re

from .sandbox import SCRATCH, repo_path

MAX_TOOL_OUTPUT = 6000
MAX_READ_LINES = 200
WRITE_LIMITED_ROLES = ("architect", "tester")
REFUSED = "ERROR: refused"


def _schema(name, description, required=(), **props):
    return {"name": name, "description": description,
            "parameters": {"type": "OBJECT", "properties": props, "required": list(required)}}


_STR, _INT, _BOOL = {"type": "STRING"}, {"type": "INTEGER"}, {"type": "BOOLEAN"}

TOOL_SCHEMAS = [
    _schema("read_file", "Read a repository file with line numbers (up to 200 lines from start_line).", ["path"],
            path=_STR, start_line=_INT),
    _schema("search", "Search Python files with a regular expression.", ["pattern"], pattern=_STR, path=_STR),
    _schema("edit_file", "Replace one exact, unique string. With empty old_text, create a new file.",
            ["path", "old_text", "new_text"], path=_STR, old_text=_STR, new_text=_STR),
    _schema("run_command", "Run a shell command in the repository root.", ["command"], command=_STR),
    _schema("finish", "End your turn. `summary` is what the next agent receives. Testers set `passed`.",
            ["summary"], summary=_STR, passed=_BOOL),
]


def truncate(text: str, limit: int = MAX_TOOL_OUTPUT) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n...[{len(text) - limit} chars omitted]...\n{text[-half:]}"


def _read(sandbox, path, start_line=1):
    lines = sandbox.read(path).splitlines()
    start = max(int(start_line), 1)
    shown = lines[start - 1:start - 1 + MAX_READ_LINES]
    body = "\n".join(f"{start + i}: {line}" for i, line in enumerate(shown))
    return f"{body}\n[{len(lines)} lines total]"


def _edit(sandbox, path, old_text, new_text):
    if not old_text:
        try:
            sandbox.read(path)
        except (FileNotFoundError, IsADirectoryError):
            sandbox.write(path, new_text)
            return f"created {path}"
        raise ValueError(f"{path} already exists; provide old_text")
    text = sandbox.read(path)
    count = text.count(old_text)
    if count != 1:
        raise ValueError(f"old_text matched {count} times in {path}; it must match exactly once")
    sandbox.write(path, text.replace(old_text, new_text))
    return f"edited {path}"


def _run(sandbox, command):
    code, output = sandbox.run(command)
    return f"exit code {code}\n{output}"


_HANDLERS = {"read_file": _read, "search": lambda s, pattern, path=".": s.search(pattern, path) or "no matches",
             "edit_file": _edit, "run_command": _run}


# A command whose exit code says whether the fix works: a test runner, or Python running a test file or a script in
# scratch. Commands that only mention such files (mkdir, cat, git diff) are not evidence.
TEST_RUNNER = re.compile(r"runtests\.py|pytest|-m unittest|-m django test|manage\.py test")
PY_SCRIPT = re.compile(r"python[\d.]*\"?\s+(?:-\S+\s+)*(?:\S*/)?(?:" + re.escape(SCRATCH) + r"/\S+|test_\w*)\.py\b")


def is_evidence(command: str) -> bool:
    command = str(command)
    return bool(TEST_RUNNER.search(command) or PY_SCRIPT.search(command))


def is_scratch(path) -> bool:
    try:
        norm = repo_path(str(path))
    except ValueError:
        return False
    return norm == SCRATCH or norm.startswith(SCRATCH + "/")


def execute_tool(sandbox, name: str, args: dict, role: str | None = None) -> str:
    """Tool failures go back to the model as text so one bad call cannot end a run."""
    handler = _HANDLERS.get(name)
    if handler is None:
        return f"ERROR: unknown tool {name}"
    if name == "edit_file" and role in WRITE_LIMITED_ROLES and not is_scratch(args.get("path", "")):
        return f"{REFUSED}: the {role} may only write files under {SCRATCH}/"
    try:
        return truncate(handler(sandbox, **args))
    except (TypeError, ValueError, OSError, UnicodeError) as e:
        return f"ERROR: {type(e).__name__}: {e}"
    except Exception as e:  # re.error and subprocess failures must not kill a paid run
        return f"ERROR: {type(e).__name__}: {e}"
