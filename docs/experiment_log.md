# Experiment Log

One entry per design change, experiment run, or decision. Format and rules: `docs/execution_plan.md` section 1.

## 2026-11-30 P0 Baseline harness
- Code: `eaaab54` / tag `v0-harness` (original harness from `main`)
- Check: 48 offline tests passed, 1 skipped (Docker test), on macOS and on the GCP VM
- Decision: work on branch `hl3945/improvements`; `main` stays untouched until each freeze point

## 2026-12-01 P0 Infrastructure
- GCP project `lht-project` on the course education billing account ($100 credit)
- APIs: Vertex AI, Compute Engine, IAP
- The Columbia organization policy forbids external IPs on VMs, so the VM has no external IP:
  SSH goes through IAP (`gcloud compute ssh mabench-vm --tunnel-through-iap`) and outbound traffic through Cloud NAT
  (`mabench-router` / `mabench-nat`, us-east4). NAT adds about $0.045 per GB, mostly Docker image pulls.
- VM `mabench-vm`: e2-standard-8, Ubuntu 22.04, 250 GB pd-balanced, us-east4-c
- Check: `pytest` 48 passed, 1 skipped; `MABENCH_DOCKER=docker pytest tests/test_docker_integration.py` 2 passed
- Cost so far: $0 model spend

## 2026-12-01 P0 Provenance and P1 fairness fixes
- Provenance: every `result.json` now records `git_commit`, `git_dirty`, `prompt_version`, `flags`, `started_at`;
  `--paid` refuses a checkout with uncommitted changes to tracked files
- Billing guard: the allowed GCP project now comes from `MABENCH_PROJECT` instead of a hard-coded teammate project;
  still exactly one project, still refused when unset
- Fairness fixes, identical for every system:
  - Django test runner hint in the shared prompt (`./tests/runtests.py --settings=test_sqlite --parallel 1 <labels>`)
  - Scratch directory `.mabench_scratch/`: Architect and Tester may write only there (for reproduction scripts);
    scratch files and bytecode are excluded from the submitted patch
  - Out-of-role `edit_file` calls are refused and traced as `tool_refused`; source changes made by the Architect
    or Tester through `run_command` are traced as `role_violation`
  - Every LLM call shows the same `[budget] used X of Y tokens` line in the system prompt
- Why: shared defects would hide coordination effects, and a Tester that cannot reproduce the bug would make the
  baseline team look weaker than a fair design
- Check: 57 passed, 1 skipped (9 new tests in `tests/test_fairness.py`)

## 2026-12-01 P5 (early) Improvements A and B as new switches
- Why now: tonight's pilot runs only `single` and `baseline`, so improved-only code cannot affect it. The final choice
  of improvements is still confirmed by the P4 diagnosis; if the data points elsewhere, this entry is superseded.
- A, `case_file`: framework-owned record of the Architect's root cause (only the Architect can change it, an empty or
  unusable reply never erases it, replaced causes are listed as rejected), files inspected with findings, and every
  fix attempt with edited files and the last test outputs. Rendered into every agent's task, capped at 6,000 chars;
  priority when trimming: root cause, latest attempt, older attempts, file notes.
- B, `escalate`: the Tester must run a reproduction script under `.mabench_scratch/`; `passed=true` is rejected unless
  the last such run exits 0 (traced as `passed_rejected`). After 2 failed rounds the team returns to the Architect for
  one re-diagnosis (traced as `escalate`); after 2 more failures it stops with `escalation_exhausted`.
- Systems: `improved` = A+B, `improved-no-A`, `improved-no-B`, `simple` = the proposal's original candidates
  (structured handoff, shared record, fix-loop limit). `baseline` and `single` code paths are unchanged.
- `prompt_version` is now computed per system from the prompts that system can show, so adding improved-only prompts
  never changes the baseline's version.
- Check: 66 passed, 1 skipped (9 new tests in `tests/test_improvements.py`, two bugs found and fixed by them: an
  empty JSON reply could overwrite the root cause, and the trimmed case file could exceed its cap).
- Prompt versions at this commit: single `18e913fd`, baseline `b2cbb0bb`, improved `adf3ac03`,
  improved-no-A `05d35222`, improved-no-B `ad047870`, simple `4d8e8c64`. From here on, `single` and `baseline` must keep
  these values; any change to them invalidates the pilot as a comparison point.

## 2026-12-01 Fix: stale Python bytecode in sandboxes
- Found by: `test_escalation_sends_team_back_to_architect` failed on the VM but passed on macOS
- Cause: an edit made within the same second that keeps the file size (`a * b` -> `a + b`) leaves the cached `.pyc`
  valid, so Python ran the old code. The Mac shell already had `PYTHONDONTWRITEBYTECODE=1`, which hid the problem.
  Real agents could hit the same case: edit, rerun, and wrongly conclude the fix had no effect.
- Fix: both sandboxes run every command with `PYTHONDONTWRITEBYTECODE=1`, identical for all systems. Environment only,
  so no `prompt_version` changes. Applied before any paid run.
- Check: new test `test_same_second_same_size_edit_is_never_hidden_by_bytecode` fails without the fix and passes
  with it; full suite 67 passed, 1 skipped with the variable unset
