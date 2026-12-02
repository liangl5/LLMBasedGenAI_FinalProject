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


SYSTEMS = {
    "single": Flags(),
    "baseline": Flags(),
    "improved": Flags(case_file=True, escalate=True),
    "improved-no-A": Flags(escalate=True),
    "improved-no-B": Flags(case_file=True),
    "simple": Flags(structured_handoff=True, shared_record=True, fix_loop_limit=True),
}


@dataclass(frozen=True)
class RunConfig:
    system: str
    token_budget: int
    model: str
    max_steps: int = 80
    temperature: float = 0.0
    max_output_tokens: int = 4096
    max_fix_loops: int = 2          # simple: stop after this many failed test rounds
    escalate_after: int = 2         # B: failed rounds before the Architect re-diagnoses
    max_rediagnoses: int = 1        # B: re-diagnoses allowed before the team stops
    case_file_chars: int = 6000     # A: cap on the rendered case file
    compact_at_chars: int = 120_000
    keep_tool_outputs: int = 3      # older tool outputs are replaced by a one-line note (all systems)

    def __post_init__(self):
        if self.system not in SYSTEMS:
            raise ValueError(f"unknown system {self.system!r}; choose from {sorted(SYSTEMS)}")
        if self.token_budget <= 0 or self.max_steps <= 0:
            raise ValueError("token_budget and max_steps must be positive")

    @property
    def flags(self) -> Flags:
        return SYSTEMS[self.system]

    def flags_dict(self) -> dict:
        return asdict(self.flags)
