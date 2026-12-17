# RQ1 Diagnosis: Where the Baseline Team Loses (dev split)

> Status: **v2, final**. The human spot-check planned in section 5 was not done. Baseline data: `results/pilot2` (archive
> `results/pilot2.tgz`, sha256 `88afcde5b6deeacf672ceb1e9f9be6933d10e458a8a4e7a89ad26fd4fbd7d75d`, summaries in
> `reports/diagnose2/`). Single-agent data: `results/pilot` (unchanged prompt `ae749257`).
>
> v1 of this diagnosis used a baseline prompt with a bug (Architect and Tester were told to edit source code, which
> they are forbidden to do). The baseline was rerun with fixed role prompts (`ffc357b6`). Both versions are compared in
> section 4.5; the main finding holds in both.

## 0. Summary

- Baseline and single agent both resolve 3 / 14 dev issues (the same three single-file issues), 0 / 7 multi-file.
- **In 10 of 11 unresolved baseline runs the Architect used the whole budget and never handed off.** In the 11th it
  handed off with 15k tokens left. The Coder started in only 4 of 14 runs.
- Fixing the prompt changed what the Architect did (reproduction experiments fell from 43% to 24% of its tokens) but
  not whether it stopped. Telling it to hand off is not enough; nothing in the framework enforces a handoff.
- Lost root causes and futile fix loops (the targets of improvements A and B) did not occur: no run reached a second
  fix round.
- Proposed first improvement: **budget-aware handoff**, enforced per-role budget shares. The second is chosen after
  re-diagnosing the team with that change.

## 1. Setup

| Item | Value |
|---|---|
| Issues | 14 dev issues (7 single-file, 7 multi-file), disjoint from the test split |
| Systems | `single` and `baseline` (Architect → Coder → Tester, free-form handoffs) |
| Model | `gemini-3.8-flash`, temperature 0, global endpoint |
| Budget | 400k tokens per issue, counting every input and output token (cached input counts fully) |
| Code | single: `2a9442e` (prompt `ae749257`); baseline v2: `cdd15eb` (prompt `ffc357b6`); clean tree for every run |
| Cost | $13.39 for the 28 v1 runs (single + baseline v1), $6.55 for the 14 baseline v2 runs |
| Scoring | official SWE-bench harness (swebench 5.0.2, `SWE-bench/SWE-bench_Verified`) |

## 2. Outcome

| System | Resolved | Single-file | Multi-file | Mean tokens | Mean LLM calls | Patch touches a gold file |
|---|---|---|---|---|---|---|
| single | 3 / 14 | 3 / 7 | 0 / 7 | 361k | 38.1 | 43% |
| baseline v2 | 3 / 14 | 3 / 7 | 0 / 7 | 376k | 45.4 | 21% |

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

| Primary failure | baseline v2 (11 unresolved) | single (11 unresolved) |
|---|---|---|
| `architect_used_budget` | **10** | – |
| `no_source_edit` | 1 (Architect handed off with 15k left) | **8** |
| `wrong_fix` | 0 | 2 |
| `incomplete_fix` | 0 | 1 |

**Every unresolved baseline run was decided inside the Architect.** In 10 of 11 the Coder never received a handoff;
in the 11th (16100) the Architect handed off after 384k tokens and the Coder ran out after 15k.

### 4.2 Where the Architect's tokens went (unresolved baseline runs)

Tokens of each Architect call are attributed to the action that call chose.

| Action | v1 prompt (11 runs) | v2 prompt (11 runs) |
|---|---|---|
| Reading and searching code | 50% | 58% |
| Writing and re-running reproduction scripts in `.mabench_scratch/` | 43% | 24% |
| `git log` / `git show` history digging | 3% | 10% |
| Running the test suite | 3% | 6% |

The v2 prompt tells the Architect that its turn ends with a handoff once the root cause is well supported and that
the Coder and Tester share its budget. It still averaged 42 calls and kept investigating until the budget ran out.

For comparison, the single agent's unresolved runs spent 70% of tokens on reading and searching, 10% on reproduction
experiments, and 9% on git history, and also usually ran out before editing (8 of 11).

### 4.3 Even successful team runs are unbalanced

| Issue | Architect | Coder | Tester | Total |
|---|---|---|---|---|
| 11880 | 153k | 81k | 34k | 268k |
| 15315 | 66k | 85k | 150k | 302k |
| 15731 | 79k | 82k | 58k | 219k |

The Coder never needed more than 85k tokens. In 15315 the Tester took half the run.

### 4.4 What the data does not show

- `fix_loops` was 0 in every run and no Coder ran more than once, so **lost root causes across fix rounds and futile
  fix loops did not occur**: the team never got that far. These problems may appear once the Architect hands off, but
  this pilot gives no evidence for them yet.
- In every run where the Coder started, the root cause reached it intact (`root_cause_retained` = true in 4 / 4).
- No Tester false passes: in the 3 runs where the Tester said passed, the official tests agreed.

### 4.5 Robustness to the prompt bug

| | v1 prompt (bug) | v2 prompt (fixed) |
|---|---|---|
| Resolved | 3 / 14 | 3 / 14 (same issues) |
| Unresolved runs where the Architect never handed off | 11 / 11 | 10 / 11 |
| Architect LLM calls per unresolved run | 41.6 | 42.1 |

The prompt fix changed the Architect's mix of actions but not the outcome, so the main finding is not an artifact of
the bug.

## 5. Human spot-check

**Not done.** We planned for a human to read the 5 runs below and mark agree or disagree with each label. The labels in
the report are therefore rule-based only, and the report lists this as a limitation.

| Run | Label | Agree? |
|---|---|---|
| baseline v2 / django__django-16100 | `no_source_edit` | |
| baseline v2 / django__django-13344 | `architect_used_budget` | |
| single / django__django-13809 | `wrong_fix` | |
| single / django__django-16631 | `incomplete_fix` | |
| single / django__django-16454 | `no_source_edit` | |

## 6. Implications for the improvements (RQ2)

The proposal says to fix the two largest problems found by diagnosis. The largest by far is **budget allocation across
roles**: the Architect does not hand off in time (10 / 11 baseline failures in v2, 11 / 11 in v1), a prompt
instruction alone does not change that, and in successful runs one role can still take half the budget.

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
