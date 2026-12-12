"""Tie every result to the exact code and prompts that produced it."""
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def git_state(root=ROOT) -> dict:
    """Commit and whether tracked files differ from it; untracked files (results, notes) do not count."""
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True,
                                text=True, check=True, timeout=30).stdout.strip()
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=root,
                                capture_output=True, text=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return {"git_commit": None, "git_dirty": None}
    return {"git_commit": commit, "git_dirty": bool(status.strip())}


def prompt_version(cfg) -> str:
    """Short hash over the prompts and tool schemas this system can show the model.

    Computed per system, so adding prompts for one system never changes another system's version.
    """
    from . import agent, systems, tools
    blob = json.dumps([systems.prompts_for(cfg), tools.TOOL_SCHEMAS, agent.NUDGE, agent.BUDGET_NOTE, agent.MASKED,
                       agent.COMPACT_PROMPT if cfg.system == "single" else None], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:8]


def provenance(cfg) -> dict:
    return {**git_state(), "prompt_version": prompt_version(cfg), "flags": cfg.flags_dict(),
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
