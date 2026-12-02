# RQ1 Diagnosis: Where the Baseline Team Loses (dev split)

> Status: **superseded for the baseline.** The baseline runs below used a prompt with a bug (see
> `docs/experiment_log.md`, 2026-12-02 "Bug: contradictory team prompts"). The baseline is being rerun with fixed
> role prompts; this version is kept as a record. The single-agent results remain valid.
>
> Original status: draft, pending the human spot-check in section 5. Data: `results/pilot` (archive `results/pilot.tgz`,
> sha256 `e1e2b000fde7b7688c58fdabd8e43da308d3419791f924d6b4de454af7f0073a`).

## 1. Setup

| Item | Value |
|---|---|
| Issues | 14 dev issues (7 single-file, 7 multi-file), disjoint from the test split |
| Systems | `single` and `baseline` (Architect → Coder → Tester, free-form handoffs) |
| Model | `gemini-3.8-flash`, temperature 0, global endpoint |
| Budget | 400k tokens per issue, counting every input and output token (cached input counts fully) |
| Code | commit `2a9442e`, clean tree for all 28 runs; prompt versions single `ae749257`, baseline `5ad34777` |
| Cost | $13.39 for 28 runs; 35% of input tokens were served from cache |
| Scoring | official SWE-bench harness (swebench 5.0.2, `SWE-bench/SWE-bench_Verified`) |

## 2. Outcome

| System | Resolved | Single-file | Multi-file | Mean tokens | Mean LLM calls | Patch touches a gold file |
|---|---|---|---|---|---|---|
| single | 3 / 14 | 3 / 7 | 0 / 7 | 361k | 38.1 | 43% |
| baseline | 3 / 14 | 3 / 7 | 0 / 7 | 376k | 44.3 | 21% |

Both systems resolve the same three issues (11880, 15315, 15731). Neither resolves any multi-file issue at 400k.

## 3. Failure rules

Each unresolved run gets exactly one primary failure: the first rule that matches, evaluated in this order on
objective evidence only (trace, submitted patch, the reference fix's file list, the official test report). The rules
were fixed in `mabench/diagnose.py` before the labels were read.

| Order | Label | Rule |
|---|---|---|
| 1 | `architect_used_budget` | Team run in which the Coder never started |
| 2 | `no_source_edit` | No source change submitted (scratch and `tests/` excluded) |
| 3 | `wrong_location` | Patch touches none of the reference fix's files |
| 4 | `incomplete_fix` | Patch touches some but not all reference files |
| 5 | `regression` | Official report shows PASS_TO_PASS failures |
| 6 | `wrong_fix` | Right files, no regressions, target tests still fail |

## 4. Findings

### 4.1 Failure ranking

| Primary failure | baseline (11 unresolved) | single (11 unresolved) |
|---|---|---|
| `architect_used_budget` | **11** | – |
| `no_source_edit` | 0 | **8** |
| `wrong_fix` | 0 | 2 |
| `incomplete_fix` | 0 | 1 |

**Every unresolved baseline run ended inside the Architect.** In all 11, the Coder never received a handoff; the
Architect used on average 407k of the 400k budget (the last call may overshoot slightly) without calling `finish`.

### 4.2 Where the Architect's tokens went (11 unresolved baseline runs)

Tokens of each Architect call are attributed to the action that call chose.

| Action | Share of Architect tokens |
|---|---|
| Reading and searching code | 50% |
| Writing and re-running reproduction scripts in `.mabench_scratch/` | 43% |
| Running the test suite | 3% |
| `git log` / `git show` history digging | 3% |

The Architect kept investigating, iterating on reproduction scripts, instead of committing to a root cause and
handing off. The prompt tells it to "find the root cause and describe the fix" but nothing tells it when to stop or how
much of the shared budget the other roles need; the remaining-budget line refers to the whole run.

For comparison, the single agent's unresolved runs spent 70% of tokens on reading and searching, 10% on reproduction
experiments, and 9% on git history, and also usually ran out before editing (8 of 11).

### 4.3 Even successful team runs are unbalanced

| Issue | Architect | Coder | Tester | Total |
|---|---|---|---|---|
| 11880 | 194k | 55k | 18k | 267k |
| 15315 | 71k | 78k | 178k | 327k |
| 15731 | 119k | 43k | 35k | 198k |

The Coder never needed more than 78k tokens. When a run succeeded, either the Architect (11880) or the Tester (15315)
took the largest share.

### 4.4 What the data does not show

- `fix_loops` was 0 in every run and no Coder ran more than once, so **lost root causes across fix rounds and futile
  fix loops did not occur**: the team never got that far. These problems may appear once the Architect hands off, but
  this pilot gives no evidence for them yet.
- In the 3 resolved team runs the root cause reached the Coder intact (`root_cause_retained` = true in 3 / 3).

## 5. Human spot-check

A human reads the 5 runs below and marks agree or disagree with the label. Result goes here before the labels are used
in the report.

| Run | Label | Agree? |
|---|---|---|
| baseline / django__django-16100 | `architect_used_budget` | |
| baseline / django__django-13344 | `architect_used_budget` | |
| single / django__django-13809 | `wrong_fix` | |
| single / django__django-16631 | `incomplete_fix` | |
| single / django__django-16454 | `no_source_edit` | |

## 6. Implications for the improvements (RQ2)

The proposal says to fix the two largest problems found by diagnosis. The largest by far is **budget allocation across
roles**: the Architect does not hand off in time (11 / 11 baseline failures), and in successful runs one role can still
take over half the budget.

The improvements written before this pilot (A: persistent case file, B: verified tests with escalation) target lost
root causes and futile fix loops, which this pilot does not observe. Recommended order:

1. **New first improvement, budget-aware handoff.** Give each role a share of the run's budget (for example
   Architect 30%, Coder 40%, Tester 30%, with unused share passed on). When a role reaches its share, the framework
   asks it once to finish now with its best current hypothesis. Mechanism metric: `coder_reached` (0 / 11 today) and
   tokens to the first source edit.
2. **Second improvement chosen by a short re-diagnosis.** Run the team with improvement 1 on the dev split, then apply
   the same rules. If lost root causes or fix loops now appear, A or B (already implemented and tested) becomes the
   second improvement; otherwise pick the next-largest loss the rules show.

## 7. Limitations

14 issues, one budget level, one model, one sample per configuration. The shares above describe this pilot only and are
used to choose improvements, not as findings about multi-agent systems in general.
