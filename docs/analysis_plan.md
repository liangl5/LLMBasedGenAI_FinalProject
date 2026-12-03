# Analysis plan (pre-registered)

Committed and tagged `v3-frozen` before the first test-split result exists. The commit time of this file is the
evidence that the comparisons below were chosen before seeing test results. Anything not listed here is exploratory
and is labeled that way in the slides and the report.

## Data

- Test split: 50 Django issues from SWE-bench Verified, 25 single-file and 25 multi-file (`data/manifest.json`).
  None of them was used for design decisions; all design work used the 14 dev issues.
- Systems, all at code `v3-frozen` with Gemini 3.8 Flash:
  - `single`: one agent with context compaction.
  - `baseline`: Architect, Coder and Tester with free-form handoffs.
  - `improved`: forced Architect handoff, plus A (case file with code anchors and a Coder edit lock) and B
    (evidence-based acceptance, empty patches skip the Tester, escalation, and a Tester verdict lock).
  - Ablations `improved-no-A` and `improved-no-B` each remove one of A and B.
- Budgets: 400k tokens (all 50 issues) and 800k tokens (multi-file first, single-file as credit allows). Which runs
  were made is fixed by `docs/test_runs.md`, not by results.
- Resolved = the official SWE-bench harness marks the issue resolved. One run per system, budget and issue.

## Exclusions

- A run that ends with `error.json` (infrastructure failure, not a model failure) is retried by rerunning the same
  command. A run that still has no `result.json` after the experiment ends is dropped from every comparison that
  involves its issue at that budget, and the report lists it.
- A run stopped by the spending cap is treated the same way. Paired tests use only issues where both systems finished.
- No run is dropped or rerun because of its outcome.

## Primary comparisons (RQ3)

Only these are tested for significance. Holm correction over the whole family (3 comparisons × number of budgets
with paired data, so at most 6 tests). Both categories are pooled on paired issues.

1. `improved` vs `baseline`, resolved rate: exact McNemar test on discordant issues.
2. `improved` vs `single`, resolved rate: exact McNemar test.
3. `improved` vs `baseline`, tokens per issue: Wilcoxon signed-rank test.

Computed by `python -m mabench.analysis results/final` into `analysis/primary_tests.csv`. With 50 issues, only a
difference of about 10 or more discordant issues in one direction can reach significance, so the report gives
effect sizes and counts alongside p-values and does not read a non-significant result as "no difference".

## Secondary results (effect sizes, no significance tests)

- Resolved rate per system × budget × category, with 95% bootstrap confidence intervals over issues.
- Hypothesis from the proposal: `single` ≥ teams at 400k and on single-file issues; teams close the gap on multi-file
  issues at 800k. Reported as the resolved-rate table and the budget curve, not as a test.
- Cost: dollars and tokens per issue and per resolved issue, latency, tool calls.
- Gap closed: `(improved − baseline) / (single − baseline)`; not reported when the denominator is below 0.05.
- Ablations (RQ2), multi-file at 400k: `improved` vs `improved-no-A` and vs `improved-no-B`, resolved rate and
  mechanism metrics.
- Mechanism metrics (RQ2), `improved` vs `baseline`, from `python -m mabench.diagnose`:
  - Architect handoff: share of runs that reach the Coder (`coder_reached`) and forced handoffs.
  - A: share of runs with a real source edit, tokens to the first source edit, localization hit and recall against
    the gold files, edit-lock refusals.
  - B: Tester false-pass and false-fail rates, forced Tester turns, verdict-lock refusals, escalations.
  - Context and handoff loss (proposal): max context length, repeated reads and searches, root-cause retention.
- Primary failure label of every unresolved run (`failure` in `diagnosis.csv`) per system, and how the mix shifts
  from `baseline` to `improved`.

## Error analysis and cases

- About 20 runs that neither `baseline` nor `improved` resolved, sampled at random with a fixed seed, are labeled by
  hand with the dev failure categories (`docs/diagnosis.md`). Two people label 5 of them independently first to check
  that the categories are applied consistently.
- Case studies: two issues where the mechanisms visibly changed the outcome, and at least one where `improved` did
  worse, chosen from the traces after the main table is computed and labeled as illustrations.

## Known limits, stated up front

- One run per cell; no noise estimate on the test split. The dev pilots give a rough idea of run-to-run variation.
- One model and one repository.
- The 800k single-file results may cover only part of the 25 issues because of credit; the report gives `n`.
- The effect of the forced handoff alone (`handoff` system) was measured on dev only.
