# Execution Plan: Improvements and Experiments (branch `hl3945/improvements`)

> Drafted 2026-11-30, revised the same day for the 12/7 presentation.
> **Two deadlines: 12/7 presentation and demo; 12/15 final report and repository.**
> Sources: `docs/Project_Proposal_zz3558_hl3945_ll3945.pdf` (the proposal) and `docs/Project-Deliverables-slides.pdf` (the rubric).
> Ground rules: every design decision uses the dev split only; the test split runs once, after the code is frozen; the baseline is never changed after the freeze; good and bad results are both kept.

---

## 0. Overview

### 0.1 Two-stage schedule

The presentation (30%) and demo (30%) are both on 12/7, so **we need real test-split results before 12/7**. The final experiment is therefore split into two stages that **use the same frozen code**:

- **Stage 1 (12/3–12/5):** test split × 3 main systems × 2 budget levels = 300 runs. This is enough for the main RQ3 comparisons and is presented as preliminary.
- **Stage 2 (12/7–12/11):** the third budget level, two ablations, and the noise check. `run.py` skips finished runs, so Stage 1 results become part of the final results with no rerun and no waste.

**Hard constraint: no system code changes after the freeze.** Otherwise the two stages cannot be merged and everything must be rerun. Feedback from the presentation goes into the analysis and the report (limitations, future work) only.

### 0.2 Timeline

| Phase | Dates | Problem addressed | Key output | git tag |
|---|---|---|---|---|
| P0 Setup and provenance | 11/30–12/1 | Process not traceable; no cloud resources | Branch, experiment log, versioned results, GCP project and VM | `v0-harness` |
| P1 Fairness fixes | 12/1 | Shared defects hide coordination effects; baseline could be called a straw man | Django test hint, scratch area for reproduction scripts, budget display | |
| P2 Measurement (essentials only) | 12/1 | Resolved rate alone lacks power; diagnosis metrics do not match the improvements | 4 core metrics, analysis plan | `v1-pilot` |
| P3+P4 Pilot and diagnosis merged (RQ1) | 12/1 night–12/2 | Model and budgets undecided; unknown where the team loses | Model and budget choice, `docs/diagnosis.md`, two improvements selected | `v2-diagnosis` |
| P5 Implement and validate improvements (RQ2) | 12/2–12/3 | Current improvements do not target the diagnosed losses | Two improvements, unit tests, one validation round on dev | `v3-frozen` |
| **P6a Final experiment, stage 1** | **12/3–12/5** | Presentation needs test-split results | 300 runs, `resolved.json` | |
| **P7a Quick analysis and case studies** | **12/5** | Presentation needs figures, main tests, cases | Main figures, 2 case studies | `v4a-presentation` |
| **P8a Demo and slides** | **12/5–12/6** | Demo and presentation | Demo recording, slides, rehearsal | |
| **Presentation** | **12/7** | | | |
| P6b Final experiment, stage 2 | 12/7–12/11 | Third budget, ablations, noise | Remaining 450 runs + noise check | |
| P7b Full analysis | 12/11–12/12 | Full statistics, ablations, error analysis | `reports/final/` | `v4-results` |
| P8b Report, README, submission | 12/12–12/15 | Final deliverables | Report, README | `v5-submission` |

### 0.3 Critical path

P0 → P1 → P3+P4 → P5 → P6a → P7a → P8a. There is no slack. If any step slips a day, cut configurations as described in "Risks and fallbacks". **Work that is off the critical path should start now in parallel**: literature review, the problem statement and background slides, and the report's Introduction and Related Work.

### 0.4 Budget ($100 education credit)

Estimates assume a Gemini Flash-class model. Check current prices on the Vertex AI pricing page before any paid run.

| Use | Cap |
|---|---|
| P3+P4 pilot and diagnosis | $10 |
| P5 dev validation (1 round, 2 if needed) | $6 |
| P6a stage 1 (300 runs) | $20 |
| P6b stage 2 (450 runs) + noise check | $28 |
| VM (e2-standard-16 from 12/1 to 12/5 for speed, then 8 cores; 250 GB disk) | $35 |
| **Total** | **$99** |

During 12/3–12/5 the VM uses 16 cores with `--workers 6`. At about $0.55 per hour it costs more than 8 cores, but it brings the 300 runs under one day. Each phase sets its own `--usd-cap`, and `spend.jsonl` records the cost of every call.

---

## 1. Provenance rules (all phases)

### 1.1 git

- Work on `hl3945/improvements`, never directly on `main`. At each tag point, open a PR into `main` or ask a teammate to review.
- Commit message format: `[P<phase>] <what was done>`, with the body saying why and which result it is based on.
- Tags are listed in the timeline. A tag is never moved. If code must change after the freeze, use a separate commit marked `[post-freeze]` and record in the log which results are affected and whether they were rerun.

### 1.2 Experiment log `docs/experiment_log.md`

Append one entry for every design change, experiment run, or decision, in a fixed format:

```
## 2026-12-02 P3+P4 baseline diagnosis
- Code: <commit hash> / tag v2-diagnosis
- Command: python -m mabench.run --split dev --systems baseline ...
- Results: results/diagnose (archive: <link>)
- Finding: 40% of runs lose the root cause in round 2; Tester false-pass rate 55%
- Decision: choose A = case file, B = failure escalation. Rationale in docs/diagnosis.md section 3
- Cost: $4.12 (cumulative $13.40)
```

This log becomes the Development History section of the report.

### 1.3 Every result maps to a code version

New fields in `result.json` (implemented in P0):

| Field | Content | Purpose |
|---|---|---|
| `git_commit` | `git rev-parse HEAD` at run time | Which code produced the result |
| `git_dirty` | Whether the working tree had uncommitted changes | Dirty results cannot be reported |
| `prompt_version` | First 8 hex chars of sha256 over all system prompts | Detect prompt changes |
| `flags` | The system's switch settings | Ablations explain themselves |
| `started_at` | Timestamp | Cross-check with the log |

With `--paid`, `run.py` refuses to start if `git_dirty=true`, so no paid result is unreproducible.

### 1.4 What to keep and where

| Content | Commit to git | Archive to GCS/Drive | Discard |
|---|---|---|---|
| Code, tests, prompts | ✅ | | |
| `data/manifest.json` (with gold file lists) | ✅ | | |
| `data/swebench_verified.parquet` | | | ✅ re-downloadable, already in .gitignore |
| Phase summaries: `summary.csv`, `paired_tests.csv`, `diagnosis.csv` | ✅ under `reports/<phase>/` | | |
| Figures (png) | ✅ under `reports/<phase>/` | | |
| `spend.jsonl` | ✅ under `reports/<phase>/` | | |
| `resolved.json` and SWE-bench summary reports | ✅ | | |
| Traces used in case studies (2 to 3 per case) | ✅ under `reports/cases/` | | |
| All `trace.jsonl`, `result.json`, `error.json` | | ✅ one `results_<phase>.tar.gz` per phase, sha256 and link in the log | |
| SWE-bench per-instance harness logs | | ✅ inside the tarball | |
| Docker images, venv | | | ✅ |

`results/` is in .gitignore, so summary files to be committed are copied to `reports/`. **Failed and unfavorable runs are archived too**; they are the evidence for the diagnosis.

---

## P0 Setup and provenance (11/30–12/1)

### P0.1 Baseline tag

- **Problem:** no reference point for "before our changes".
- **How:** tag `v0-harness` on the current `main` commit `eaaab54`.
- **Output:** the tag.
- **Provenance:** first log entry, noting this is the teammate's original harness with 48 offline tests passing.

### P0.2 Versioned results

- **Problem:** `result.json` cannot tell which code version produced it.
- **How:** write the fields from section 1.3 in `run_system` / `run_one`; refuse paid runs on a dirty tree.
- **Output:** 5 new fields in `result.json`; new tests `test_result_has_provenance` and `test_paid_refuses_dirty_tree`.
- **Provenance:** commit `[P0] record git commit and prompt version in results`.

### P0.3 Configurable billing project

- **Problem:** `config.py` hard-codes a teammate's project, but the education credit is on our own project.
- **How:** read `ALLOWED_PROJECT` from the environment variable `MABENCH_PROJECT` and still refuse when it is unset. Keep the "exactly one allowed project" guard instead of accepting any project.
- **Output:** config change and updated tests; one new row in the README troubleshooting table.
- **Provenance:** commit; the log records which project and billing account are used (never the coupon code).

### P0.4 GCP and VM

- **Problem:** the Mac is arm64 and cannot run the x86 SWE-bench images.
- **How:** redeem the education credit → create a project linked to that billing account → enable the Vertex AI and Compute APIs → set an $80 budget alert → create an Ubuntu 22.04 VM with a 250 GB disk → install Docker, Python, and a gcloud configuration named `genai-final` → pass `pytest` and the Docker integration test.
- **Output:** a VM that passes `tests/test_docker_integration.py`.
- **Provenance:** a new README section "Running on a Linux / GCP VM" with every command (the rubric's Environment setup guide). The log records VM size and zone.

**P0 done when:** `pytest` passes on the VM, `result.json` carries the version fields, and the log has 2 to 3 entries.

---

## P1 Fairness fixes (12/1)

These changes **apply to every system**. They remove shared defects that would hide coordination effects, and they make the baseline credible. They are not "improvements" and belong in the experimental setup section of the report.

### P1.1 Django test hint

- **Problem:** Django does not run under plain pytest, so every system wastes tokens finding the test command, which hides coordination differences.
- **How:** add one sentence with an example to the shared `BASE` prompt: run tests with `./tests/runtests.py <module path>`.
- **Output:** prompt change; `prompt_version` changes with it.
- **Provenance:** commit and log entry stating this setting is identical for all systems.

### P1.2 Scratch area for reproduction scripts

- **Problem:** (a) the Tester cannot write files, so it cannot write a reproduction script and its `passed` verdict has little basis, which handicaps the team from the start; (b) `diff()` includes every new file in the patch, so the single agent's reproduction scripts are submitted too.
- **How:**
  1. Define `/testbed/.mabench_scratch/` as a scratch directory that every role may write to, and say so in the prompts.
  2. `edit_file` lets the Architect and Tester write only inside the scratch directory; the Coder and the single agent are unrestricted.
  3. `diff()` excludes the scratch directory, so the patch contains source changes only.
- **Output:** sandbox and tool changes; tests `test_scratch_files_not_in_patch` and `test_tester_can_only_write_scratch`.
- **Provenance:** commit and log entry. The report cites this fix to answer whether the baseline was handicapped.

### P1.3 Role-violation tracking

- **Problem:** "the Architect must not edit files" exists only in the prompt; it is neither enforced nor counted.
- **How:** P1.2 enforces it at the tool level; also record each refused call in the trace so the diagnosis can count `role_violations`.
- **Output:** a new trace event type `tool_refused`.
- **Provenance:** commit.

### P1.4 Remaining-budget display (all systems)

- **Problem:** no agent knows how much budget is left. If only the improved team got this, we could not tell whether gains come from the coordination design or from budget awareness.
- **How:** before every LLM call, append `[budget] used X / Y tokens` to the last user message, identically for all systems.
- **Output:** agent change; a test that checks the line is present and the numbers are right.
- **Provenance:** commit and log entry.

**P1 done when:** all offline tests pass, and a FakeLLM run on one dev issue goes through Docker on the VM with no scratch files in the patch.

---

## P2 Measurement upgrades (12/1, parallel with P1)

> **Before 12/7, essentials only:** P2.1; from P2.2 only `localization_hit`, `false_pass`, `root_cause_retained`, and `stop_reason`; P2.3 analysis plan; from P2.4 only `primary_tests.csv`, `cost_frontier.png`, and `mechanism.png`. Everything else (`localization_recall`, `tokens_to_first_gold_edit`, `tokens_after_last_progress`, `role_violations`, `ablation.csv`, `gap_closed.csv`, `stop_reasons.png`, bootstrap confidence intervals) moves to P7b. These are computed from traces and results and do not touch system code, so adding them after the freeze does not affect the experiment.

### P2.1 Gold file lists in the manifest

- **Problem:** without intermediate metrics only the resolved rate is available, and differences on 25 issues per category rarely reach significance.
- **How:** when building the manifest, extract `gold_files` from the gold patch. It is used for evaluation only and **never enters any prompt**; a test checks that prompts contain no gold information.
- **Output:** a `gold_files` field on every manifest entry. Issue selection is unchanged because it is hash-based.
- **Provenance:** commit; the log states the instance_ids are identical to the old manifest.

### P2.2 New diagnosis metrics

Added to `trace_metrics` in `diagnose.py`:

| Metric | Definition | Question it answers |
|---|---|---|
| `localization_hit` | Whether the final patch touches any `gold_files` | Was the bug located correctly |
| `localization_recall` | Fraction of `gold_files` covered by the patch | Were multi-file fixes complete |
| `tokens_to_first_gold_edit` | Tokens used before the first successful edit to a gold file; the budget if never | Localization efficiency |
| `false_pass` | Tester said passed but the official harness says unresolved (needs `resolved.json`) | Tester misjudgment |
| `root_cause_retained` | Whether the last Coder input still contains the files the Architect named | Was the root cause lost in handoff |
| `stop_reason` distribution | Finished, budget exhausted, steps exhausted, fix-loop limit | Was the budget sufficient |
| `tokens_after_last_progress` | Tokens spent after the last successful edit | Futile loops |
| `role_violations` | Number of refused out-of-role calls | Role discipline |

- **Output:** these columns in `diagnosis.csv`; in `tests/test_analysis.py`, at least one known-input, known-output test per metric.
- **Provenance:** commit.

### P2.3 Pre-registered analysis plan

- **Problem:** the current analysis compares every pair of systems, about 60 tests under Holm correction, which leaves almost no chance of significance; choosing comparisons afterwards invites criticism.
- **How:** create `docs/analysis_plan.md` and **commit it before P6a starts**, stating:
  - **Primary comparisons** (the only ones tested for significance, Holm-corrected):
    1. improved vs baseline, resolved rate (McNemar stratified by category, pooled), once per budget
    2. improved vs single, same as above
    3. improved vs baseline, tokens per issue (Wilcoxon)
  - **Secondary metrics** (effect sizes with 95% bootstrap confidence intervals, no significance tests): localization hit rate, false-pass rate, root-cause retention, gap closed, each ablation.
  - **Gap closed:** `(improved − baseline) / (single − baseline)`; not reported when the denominator is below 0.05.
  - **Exclusions:** runs with `error.json` are retried until they succeed; runs that still fail count as unresolved and are reported separately.
- **Output:** analysis_plan.md.
- **Provenance:** its commit time precedes the first result in `results/final`, which is the evidence of pre-registration.

### P2.4 Analysis scripts and figures

Added to `analysis.py`:

| Output | Content |
|---|---|
| `primary_tests.csv` | Only the primary comparisons from the analysis plan |
| `secondary_metrics.csv` | Secondary metrics with bootstrap confidence intervals |
| `ablation.csv` | Differences between improved and each ablation |
| `gap_closed.csv` | By budget and category |
| `cost_frontier.png` | Mean actual tokens on x, resolved rate on y, one line per system, one panel each for single-file and multi-file |
| `mechanism.png` | Baseline vs improved on root-cause retention, false-pass rate, and repeated reads |
| `stop_reasons.png` | Stacked bars of stop reasons per system |

- **Output:** new functions with unit tests on synthetic data.
- **Provenance:** commit, then tag `v1-pilot`.

**P2 done when:** every new table and figure can be generated from the `--sample` scripted data.

---

## P3+P4 Pilot and diagnosis merged, RQ1 (12/1 night–12/2)

The pilot and the diagnosis were originally two days apart; they now share one run. The same dev results set the budgets and diagnose the baseline. The noise check moves to P6b.

### P3.1 Choose the model (12/1 night, about 1 hour)

- **Problem:** the model is undecided, so price and capability are unknown.
- **How:** on 2 dev issues (one single-file, one multi-file), run the single system at a 200k budget with a Flash-class and a Pro-class model, about $0.1 to $1 each.
- **Decision rule:** use Flash if it resolves or correctly localizes at least one; if neither model finds the right direction, consider Pro and cut configurations per "Risks and fallbacks".
- **Output:** log entry with model name, price, tokens, and outcome of both runs.

### P3.2 Combined pilot and diagnosis run (12/1 night to 12/2 morning)

- **How:** all 14 dev issues, single and baseline, 3 candidate budgets (50k, 100k, 200k), 84 runs, cap $10. Start in the evening and read results the next morning. Then run `mabench.evaluate` and `mabench.diagnose` on the dev results.
- **Why:** 14 issues are more reliable than the original 3 per category; the baseline runs double as the RQ1 diagnosis data; the single runs give the gap.
- **Decision 1, budgets:** choose 2 of the 3 levels for P6a and keep the third for P6b. Target: baseline `stop=token_budget` around 50% to 70% at the low level and 10% to 30% at the high level, with an overall resolved rate clearly above 0. If no level fits, shift all levels and run the extra level during P5.
- **Output:** `reports/pilot/summary.csv` and the budget decision in the log.

### P4.1 Manual failure taxonomy (12/2 afternoon)

- **Problem:** automatic metrics show where budget is wasted but not why tasks fail (the proposal asks "where tasks fail").
- **How:** read the trace of every unresolved baseline run and assign one primary failure category. The three of us split the runs and double-label 5 of them to check agreement:

| Category | Criterion |
|---|---|
| Wrong localization | The patch does not touch any gold file |
| Incomplete fix | Touches gold files but unresolved; a multi-file bug only partly changed |
| Root cause lost | The Architect named the right files but the Coder later edited other files |
| Tester false pass | The Tester said passed but the issue is unresolved |
| Futile loop | Patches barely change across fix rounds until the budget runs out |
| Budget too small | Right direction, but the budget ran out before finishing |
| Regression | Fixes the issue but breaks other tests |

- **Output:** `reports/diagnose/failure_labels.csv` (instance_id, system, budget, category, one-line reason, labeler).
- **Provenance:** commit the csv; it is the raw data for the report's error analysis.

### P4.2 Diagnosis write-up and choice of improvements (12/2 evening)

- **How:** write `docs/diagnosis.md`:
  1. Ranking of budget waste: average share of tokens per waste type
  2. Ranking of failure causes: share of unresolved runs per category
  3. **The two chosen improvements**, each with the problem it targets and the metric expected to drop
- **Expected choice** (the data decides; if it points elsewhere, choose differently):
  - **A: case file**, targeting "root cause lost" and cross-role repeated reads
  - **B: failure escalation**, targeting "futile loops" and "Tester false pass"
- **To save time:** start coding A and B during 12/2 and confirm them once the diagnosis is in. If the diagnosis points elsewhere, switch to the matching improvement and record why in the log.
- **Output:** diagnosis.md, then tag `v2-diagnosis`. This document answers RQ1, justifies the choice of improvements, and is used in the presentation.

---

## P5 Implement and validate improvements, RQ2 (12/2–12/3)

### P5.1 Improvement A: case file

- **Problem:** the handoff is overwritten at every step, so the Architect's root cause is gone by round two; the shared record keeps only edited files and recent commands, not what was read, what was found, or how tests went.
- **How:**
  1. Add `case_file` to `TeamState` with `root_cause` (writable by the Architect only), `files_inspected` (file plus a one-line finding), and `attempts` (per fix round: edited files, test command, exit code, first 30 lines of failure output).
  2. Every agent's task includes the full case file, capped at 6,000 characters; beyond that, keep the root cause and the last 2 attempts.
  3. Extend the `finish` JSON with a `findings` field that the framework merges into the file, so the model never rewrites the whole file itself.
- **Switch:** `case_file`. Keep the original `structured_handoff` and `shared_record` code; the report can mention them as the "simple version", but they are not run if time is short.
- **Tests:** the root cause is still in the Coder's input in round 3; truncation rule beyond the cap; malformed JSON never clears the root cause.
- **Expected mechanism metrics:** `root_cause_retained` rises, `cross_role_repeats` falls.

### P5.2 Improvement B: failure escalation

- **Problem:** after a failed test the Tester always returns to the Coder, so a wrong root cause keeps the team fixing in the wrong direction; the existing fix-loop limit only stops early, the saved budget is never used, and the resolved rate cannot improve.
- **How:**
  1. The Tester must first run the reproduction script in the scratch directory. If it still fails, `passed` is rejected, enforced by the framework.
  2. After 2 consecutive failed fix rounds, route back to the Architect with the failure records from the case file and ask for a new diagnosis, which may overturn the old root cause.
  3. At most 1 re-diagnosis; stop only if it fails again.
- **Switch:** `escalate`. Keep the original `fix_loop_limit` code.
- **Tests:** a FakeLLM script where the first root cause is wrong, escalation fires after 2 failures, and the second root cause fixes the bug; `passed` is rejected while the reproduction script fails.
- **Expected mechanism metrics:** `false_pass` falls; localization hit rate rises on multi-file issues.

### P5.3 System list

| System | Switches | When it runs |
|---|---|---|
| `single` | none | P6a |
| `baseline` | none, frozen | P6a |
| `improved` | A + B | P6a |
| `improved-no-A` | B | P6b (ablation) |
| `improved-no-B` | A | P6b (ablation) |

### P5.4 Validation on dev (12/3 morning)

- **How:** run improved on all 14 dev issues at the 2 budgets chosen in P3.2, 28 runs, cap $6, and compare mechanism metrics with the matching baseline runs from P3.2. **One round only.** Fix and rerun once only if there is an obvious bug, such as the case file not being passed on or escalation never firing.
- **Pass criterion:** the expected metrics move in the right direction; dev is too small to require significance. No new serious failure category appears.
- **If it fails:** record why in the log and freeze anyway, then go to P6a. State it honestly in the presentation and report; that is also an answer to RQ2.
- **Output:** `reports/dev_validation/mechanism.png` and a comparison table.

### P5.5 Freeze (before 12/3 noon)

- Merge into `main` after a teammate's review.
- Commit the final `docs/analysis_plan.md`; **its timestamp must precede the first P6a result**.
- Tag `v3-frozen`. **From here until 12/15, the baseline, prompts, and system code do not change.** Analysis scripts, the demo, and documents may still change.

---

## P6a Final experiment, stage 1 (12/3 noon–12/5 morning)

### P6a.1 Run

- **How:** test split, 50 issues × 3 systems (single, baseline, improved) × the 2 budgets from P3.2 = 300 runs. VM with 16 cores, `--workers 6`, `--usd-cap 20`, inside tmux. Expected to finish during 12/4.
- **Monitoring:** every 4 hours check cumulative cost in `spend.jsonl`, the number of finished runs, and the number of `error.json` files; when disk use passes 80%, run `docker image prune -a -f`.
- **Failures:** rerun the same command; finished runs are skipped. Record every rerun in the log.
- **If behind** (under 70% done on 12/4 evening): stop the higher budget so the lower budget is complete for all 3 systems × 50 issues; the higher budget moves to P6b.

### P6a.2 Scoring (12/4 evening–12/5 morning)

- Run `python -m mabench.evaluate results/final`.
- **Output:** `resolved.json` and SWE-bench reports per system and budget.
- **Provenance:** archive the tarball with its sha256 in the log; copy `resolved.json` and the summary reports to `reports/presentation/`.

---

## P7a Quick analysis and case studies (12/5)

- **Analysis:** run `diagnose` and `analysis`; look only at the primary comparisons in the analysis plan.
- **Output** in `reports/presentation/`:
  - `resolved_rate.png`: resolved rate for 2 budgets × 2 categories
  - `cost_frontier.png`: actual tokens vs resolved rate
  - `mechanism.png`: baseline vs improved on root-cause retention, false-pass rate, localization hit rate
  - `primary_tests.csv`: test results for the primary comparisons
- **Cases:** pick 2 issues where the baseline lost the root cause or looped futilely and the improved team kept the root cause or recovered through escalation. Copy the traces to `reports/cases/` with a short write-up for each. If improved did worse somewhere, mention it on a slide.
- **Wording:** every number is labeled "preliminary: 2 of 3 budgets, ablations pending".
- Tag `v4a-presentation`.

---

## P8a Demo and slides (12/5–12/6)

### P8a.1 Demo

- **How:** extend `demo.html` to (a) show the current case file and (b) highlight escalation events and root-cause changes. This touches the demo only, not system code, so it is allowed after the freeze.
- **Live plan:** replay the 2 P7a cases with the three systems side by side. Optionally add one live run, only on a dev issue that previously finished quickly.
- **Backup recording:** 3 to 5 minutes, `reports/demo.mp4` or a Drive link, **done by 12/6 evening**.
- **Rubric points** (Demo 30%): code structure and documentation, unit tests, error handling, working features. The demo should briefly show the offline test suite passing, a rerun skipping finished runs after an error, and the spending cap.

### P8a.2 Slides

Following the rubric's three presentation parts, 10% each:

| Part | Content | Source |
|---|---|---|
| Problem Statement | Background, limits of related work, RQs, hypotheses, scope | Proposal; teammates prepare early |
| Major Contributions | Fair comparison harness; diagnosis method; design of the two improvements | P1, P4, P5 |
| Evaluation | Main results, mechanism metrics, cases, limitations and next steps (stage 2) | P7a |

- Full rehearsal with all three of us on 12/6 afternoon, timed.

---

## P6b Final experiment, stage 2 (12/7–12/11)

- **How:** same frozen code, adding:
  1. Third budget × 3 main systems × 50 issues = 150 runs
  2. Ablations: improved-no-A and improved-no-B × 3 budgets × 50 issues = 300 runs
  3. Noise check: 5 dev issues, single and baseline at the middle budget, each repeated twice, 20 runs, written up in `reports/final/noise.md`
- Switch the VM back to 8 cores with `--workers 3`, and set `--usd-cap` to a cumulative $48 (P6a + P6b).
- **Over-budget fallback** (written in the log in advance, not decided on the spot): first drop the ablations at the lowest budget, then drop improved-no-B; never cut the primary comparisons.
- Score the new runs with evaluate; they merge into the same `results/final`.

---

## P7b Full analysis (12/11–12/12)

- Add the metrics and figures deferred from P2: `localization_recall`, `tokens_to_first_gold_edit`, `tokens_after_last_progress`, `role_violations`, `ablation.csv`, `gap_closed.csv`, `stop_reasons.png`, bootstrap confidence intervals.
- **Error analysis:** sample about 20 test runs that neither baseline nor improved resolved, label them with the P4.1 categories, and produce `reports/final/failure_labels.csv` plus a table of category shifts between the two systems.
- **Compare with the presentation:** record in the log which preliminary conclusions held and which did not; the report says so too.
- **Output:** all tables and figures in `reports/final/`.
- Tag `v4-results`.

---

## P8b Report, README, submission (12/12–12/15)

### P8b.1 README

Complete the rubric's GitHub repo requirements:
- Results summary table and main figures
- Full reproduction steps on Linux / a GCP VM
- What each tag corresponds to
- Links and sha256 for the archived data
- Troubleshooting for VM, disk, and spending-cap issues

### P8b.2 Report outline (mapped to the rubric)

| Section | Content | Source |
|---|---|---|
| Introduction | Problem, motivation, RQs, hypotheses | Proposal |
| Related work | Multi-agent coding frameworks, SWE-bench, budget-controlled comparisons | Teammates from 12/1 (worth 4%, write it carefully) |
| Method | The three systems, fairness settings, budget accounting | P1, P5 |
| Development history | Diagnosis → selection → validation | Experiment log |
| RQ1 Diagnosis | Rankings of budget waste and failure causes | P4 |
| RQ2 Improvements | Mechanism metrics, ablations | P5, P7b |
| RQ3 Comparison | Primary tests, cost frontier, gap closed | P7b |
| Error analysis & case studies | | P7a, P7b |
| Limitations | Sample size, single model, single repository, noise | P6b noise check |

- Tag `v5-submission` before submitting on 12/15.

---

## Risks and fallbacks

| Risk | Signal | Fallback |
|---|---|---|
| VM or GCP setup delays | Docker integration test still failing on 12/1 evening | Run P3.2 on the teammate's existing WSL machine while fixing the VM |
| Flash resolves almost nothing | Neither P3.1 issue is localized correctly | Switch to Pro; P6a becomes 1 budget × 3 systems; P6b ablations at 1 budget only; use teammates' credits |
| P5 misses the 12/3 noon freeze | Unit tests still failing on 12/3 morning | Ship A only and use the original fix_loop_limit in place of B; freeze by 12/3 evening at the latest; P6a runs 1 budget |
| P6a does not finish | Under 70% done on 12/4 evening | Keep complete results at the lower budget; the higher budget moves to P6b |
| P6a not scored in time | No `resolved.json` by 12/5 noon | Present dev results (P3.2 + P5.4), clearly labeled as dev; test results go in the final report |
| Improvements show no effect on dev | P5.4 metrics move the wrong way | Freeze anyway and report honestly; the RQ2 answer becomes "these changes do not fix the diagnosed problems", which is still a valid result |
| Pressure to change the system after the presentation | Feedback received | Do not change system code, or the two stages cannot be merged; reflect feedback in the analysis, limitations, and future work |
| VM disk full | Docker reports no space | Prune images or grow the disk to 400 GB |
| Overspending | Cumulative `spend.jsonl` exceeds a phase cap | `--usd-cap` stops automatically; log it, then decide |

## Suggested division of work (to confirm with the team)

The compressed schedule only works in parallel:

| Dates | Haotian (this branch) | Teammate 1 | Teammate 2 |
|---|---|---|---|
| 11/30–12/1 | P0 to P2 code changes | Create the VM, set up the environment, run the Docker integration test | Literature review, Problem Statement slides |
| 12/2 | P5 improvements | Monitor P3.2, run evaluate and diagnose | Failure taxonomy labeling |
| 12/3–12/4 | Freeze, merge, launch P6a | Monitor P6a | Failure labeling, Contributions slides |
| 12/5 | P7a analysis and cases | Scoring, figures | demo.html changes |
| 12/6 | Demo recording | Evaluation slides | Rehearsal |
| 12/7–12/11 | Monitor P6b, P7b analysis | Report Method and Results | Report Introduction and Related Work |
| 12/12–12/15 | README, final checks | Report wrap-up | Report wrap-up |
