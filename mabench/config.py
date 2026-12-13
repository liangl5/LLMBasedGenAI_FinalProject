"""Experiment configuration. Everything except `Flags` is shared by all systems."""
import os
from dataclasses import asdict, dataclass

PROJECT_ENV = "MABENCH_PROJECT"
GCLOUD_CONFIG = "genai-final"
CREDIT_CONFIRMED_ENV = "MABENCH_CREDIT_CONFIRMED"


def allowed_project():
    """The single GCP project paid runs may bill, set per machine so credentials never live in the repo."""
    return os.environ.get(PROJECT_ENV) or None


@dataclass(frozen=True)
class Flags:
    # The original simple candidates from the proposal.
    structured_handoff: bool = False
    shared_record: bool = False
    fix_loop_limit: bool = False
    # Our improvements. A: a persistent case file. B: verified tests and escalation back to the Architect.
    case_file: bool = False
    escalate: bool = False
    # Budget-aware handoff: each role turn gets an enforced share of the remaining budget (chosen from the pilot
    # diagnosis, where the Architect never handed off in 10 of 11 failed baseline runs).
    role_budget: bool = False
    # A+: the Architect names the exact lines to change and the framework copies them into the case file, so the
    # Coder does not re-read what the Architect already read (90-98% of Coder reads in the handoff pilot).
    code_anchors: bool = False
    # Edit checkpoint (part of improvement 2, from pilot4): a Coder turn that has used part of its share without any
    # source edit is told once to make its best edit now. In pilot4 the Coder never attempted an edit on multi-file
    # issues even with the right code in its task.
    edit_checkpoint: bool = False


SYSTEMS = {
    "single": Flags(),
    "baseline": Flags(),
    # Final improved team (decided 2026-12-02): handoff + A+ (case file with code anchors) + B (verified tests and
    # escalation). The ablations drop one improvement each and keep the handoff, which the others build on.
    # Improvement 1 = handoff. Improvement 2 = case file + code anchors + edit checkpoint ("A").
    # B = evidence-based acceptance + escalation. Each ablation drops one group and keeps the rest.
    "improved": Flags(role_budget=True, case_file=True, code_anchors=True, edit_checkpoint=True, escalate=True),
    "improved-no-A": Flags(role_budget=True, escalate=True),
    "improved-no-B": Flags(role_budget=True, case_file=True, code_anchors=True, edit_checkpoint=True),
    "simple": Flags(structured_handoff=True, shared_record=True, fix_loop_limit=True),
    "handoff": Flags(role_budget=True),
}


@dataclass(frozen=True)
class RunConfig:
    system: str
    token_budget: int
    model: str
    # LLM calls allowed per run. None = 80 per 400k tokens, at least 80, the same for every system. Runs at or below
    # 400k are unchanged; at 800k a fixed 80 stopped 7 of 14 pilot4 runs before the token budget.
    max_steps: int | None = None
    temperature: float = 0.0
    max_output_tokens: int = 4096
    max_fix_loops: int = 2          # simple: stop after this many failed test rounds
    escalate_after: int = 2         # B: failed rounds before the Architect re-diagnoses
    max_rediagnoses: int = 1        # B: re-diagnoses allowed before the team stops
    case_file_chars: int = 6000     # A: cap on the rendered case file
    verdict_lock_share: float = 0.6     # B: share of a Tester turn's allowance after which only test runs and finish work
    edit_checkpoint_share: float = 0.4  # A: share of a Coder turn's allowance after which it is told to edit
    max_anchors: int = 3            # A+: code locations copied into the case file
    anchor_lines: int = 60          # A+: longest excerpt per location
    anchor_chars: int = 9000        # A+: cap on all excerpts together
    # Handoff: target shares of the run's budget for architect, coder, tester. Each turn gets
    # share(role) / (share(role) + shares of the roles that can still follow it) of the tokens remaining,
    # so whatever a role leaves unused flows to the roles after it.
    role_shares: tuple = (("architect", 0.35), ("coder", 0.35), ("tester", 0.30))
    compact_at_chars: int = 120_000
    keep_tool_outputs: int = 3      # older tool outputs are replaced by a one-line note (all systems)

    def __post_init__(self):
        if self.max_steps is None:
            object.__setattr__(self, "max_steps", max(80, self.token_budget * 80 // 400_000))
        if self.system not in SYSTEMS:
            raise ValueError(f"unknown system {self.system!r}; choose from {sorted(SYSTEMS)}")
        if self.token_budget <= 0 or self.max_steps <= 0:
            raise ValueError("token_budget and max_steps must be positive")

    @property
    def flags(self) -> Flags:
        return SYSTEMS[self.system]

    def flags_dict(self) -> dict:
        return asdict(self.flags)
