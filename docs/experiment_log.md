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

## 2026-12-01 Smoke test and cost controls
- Model: `gemini-3.8-flash` on the global endpoint (`gemini-2.5-flash` and `gemini-2.5-pro` return 404 on this project).
  List price $1.50 / $7.50 per 1M input / output tokens; a 50% credit-back promotion runs until 2026-12-31, but whether
  it applies to the education credit is unknown, so caps use list prices.
- Smoke run: `single`, 1 dev issue per category, 200k budget. Both runs (django__django-15563, django__django-16100)
  stopped at `token_budget` after 14 and 16 LLM calls with **empty patches**; cost $0.65 in total.
- Diagnosis from the traces: the agent explored sensibly, but every call resends the whole history, and each file read
  added about 8,000 chars that stayed in context. Cumulative input grew quadratically (call 14 alone sent 28k tokens),
  so 96% of the budget was input and the runs ended before any edit. Real SWE-bench agents need 30 to 60 steps.
- Changes, identical for every system (shared agent loop and tools):
  - Observation masking: only the last 3 tool outputs stay in full; older ones become a one-line note such as
    `read_file(path=..., start_line=...) returned N chars`. The stored history is unchanged.
  - `read_file` returns up to 200 lines (was 400); tool output cap 6,000 chars (was 8,000).
  - Gemini's `cachedContentTokenCount` is recorded per call and in `result.json`. The token budget still counts cached
    input fully; only the dollar cost uses the cached rate (`--usd-cached`, default 10% of the input price).
  - Money reserved per in-flight run now assumes 10% output tokens instead of pricing every token as output; the old
    rule blocked a valid second smoke run.
- Prompt versions after this change: single `502b2969`, baseline `d182b439`, improved `0503a54e`, improved-no-A `37228f0f`, improved-no-B `266ae478`, simple `5fcaded8`. These replace the earlier values; no pilot had run yet.
- Check: 72 passed, 1 skipped (5 new tests in `tests/test_cost_control.py`).

## 2026-12-01 Second smoke test (400k budget, masking on)
- `single` with `gemini-3.8-flash`, same 2 dev issues: 41 and 37 LLM calls (was 14 and 16), per-call input stayed
  between 5k and 23k tokens, so masking works. Both still stopped at `token_budget`. Cost $1.39.
- django__django-15563: after 27 steps of reading, the agent wrote a new test in `tests/model_inheritance/tests.py` and
  never edited source code. That patch cannot resolve the issue and would collide with SWE-bench's own test patch.
- django__django-16100 (a one-decorator fix): the agent re-read the same regions of `options.py` several times and
  spent many steps on `git log`, and ran out of budget before editing.
- `cachedContentTokenCount` was 0 on every call: the budget line sat in the system prompt and changed every call, so
  no prefix was ever identical.
- Changes, identical for every system:
  - The budget line moves to the end of the newest message; everything before it is byte-identical between calls.
  - Shared prompt asks the agent to work economically (search before reading, read only what is needed, do not re-read,
    edit the source once the cause is clear) and says new tests belong in `.mabench_scratch/`.
  - The submitted patch excludes the repository's `tests/` directory, so agent test edits cannot collide with the
    SWE-bench test patch.
- Prompt versions: single `ae749257`, baseline `5ad34777`, improved `5dcb010c`, improved-no-A `3aede5fc`, improved-no-B `b4f9f0f6`, simple `2e637793`.
- Check: 74 passed, 1 skipped.
- Spend so far: $2.04 (smoke 1 $0.65, smoke 2 $1.39).

## 2026-12-01 Fix: evaluation dataset for swebench 5
- `mabench.evaluate` failed with `KeyError: 'image'` on the first non-empty patches. swebench 5.0.2 reads `image`,
  `eval_script`, and `log_parser` from the dataset, and only `SWE-bench/SWE-bench_Verified` has those columns
  (`princeton-nlp/SWE-bench_Verified` does not). Both have the same 500 instances; the image for django__django-16100
  is `swebench/sweb.eval.x86_64.django_1776_django-16100:latest`, identical to the image our sandbox runs.
- Fix: `evaluate.py` now scores against `SWE-bench/SWE-bench_Verified`. No experiment results change.

## 2026-12-02 P3+P4 Pilot and baseline diagnosis
- Command: `python -m mabench.run --split dev --systems single baseline --budgets 400000 --exp results/pilot
  --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap 20 --paid --docker docker --workers 4`
- Code: `2a9442e`, clean tree for all 28 runs. 28 done, 0 errors. Cost $13.39; 35% of input tokens cached.
- Archive: `results/pilot.tgz` sha256 `e1e2b000fde7b7688c58fdabd8e43da308d3419791f924d6b4de454af7f0073a`;
  summaries committed under `reports/diagnose/`.
- Scoring: single 3/14, baseline 3/14, the same three issues (11880, 15315, 15731); 0/7 multi-file for both.
- Diagnosis tooling: `gold_files` added to the manifest (evaluation only; issue selection unchanged), new metrics
  (localization, tokens to first source edit, root cause retained, tester false pass, git-history commands), and
  rule-based failure labels from objective evidence (`docs/diagnosis.md` section 3). Fixed a metric bug that counted
  `.mabench_scratch/` files as source.
- Finding: all 11 unresolved baseline runs ended inside the Architect; the Coder never started. The Architect spent 50%
  of its tokens reading and searching and 43% writing and re-running reproduction scripts. No fix loops occurred, so
  lost root causes across rounds and futile loops (the targets of A and B) were not observed.
- Decision pending: replace the first improvement with a budget-aware handoff between roles, then choose the second
  improvement by re-diagnosing the team with that change. See `docs/diagnosis.md` section 6.
- Spend so far: $17.47.

## 2026-12-02 Bug: contradictory team prompts in the pilot baseline
- Found while checking why all 11 unresolved baseline runs ended inside the Architect. The harness itself worked: the
  Architect called `finish` normally in 4 runs, no tool calls were refused, and there was 1 nudge in 14 runs.
- Cause: the economy advice added on 2026-12-01 after the second smoke test went into the prompt shared by every role.
  It told every role to "fix the bug in the source code" and "edit the source as soon as you understand the cause",
  which contradicts the Architect's and Tester's "do not edit source files". The Architect's turn had no reachable end,
  and it was never told that the Coder and Tester share its budget. This made the pilot baseline a straw man.
- Fix: role-specific prompts. Single agent prompt unchanged (still `ae749257`, so its 14 pilot runs stay valid). Team
  roles share the environment facts and the economy advice, plus: Architect ends its turn with a handoff once the root
  cause is well supported and is told the Coder and Tester work after it on the same budget; Coder implements as soon
  as it understands the plan; Tester verifies and finishes. Telling roles about the shared budget describes the setup;
  enforcing per-role shares remains a candidate improvement.
- Prompt versions: single `ae749257`, baseline `ffc357b6`, improved `c439b24d`, improved-no-A `e06613b8`,
  improved-no-B `f29cd2e4`, simple `b121ddb6`.
- Tests: 80 passed, 1 skipped. New tests pin the single prompt version and check that no role is told to do what it is
  forbidden to do.
- Consequence: the baseline diagnosis in `results/pilot` (prompt `5ad34777`) is kept as a record but superseded; the
  baseline is rerun on the same 14 dev issues into `results/pilot2`.

## 2026-12-02 Baseline rerun with fixed role prompts (pilot2)
- Command: `python -m mabench.run --split dev --systems baseline --budgets 400000 --exp results/pilot2 ...` then
  `python -m mabench.evaluate results/pilot2`. Code `cdd15eb`, baseline prompt `ffc357b6`, clean tree, 14 done,
  0 errors, $6.55.
- Archive: `results/pilot2.tgz` sha256 `88afcde5b6deeacf672ceb1e9f9be6933d10e458a8a4e7a89ad26fd4fbd7d75d`;
  summaries in `reports/diagnose2/`.
- Result: 3/14 resolved, the same three issues as before. In 10 of 11 unresolved runs the Architect still used the
  whole budget; in the 11th it handed off with 15k tokens left. The Coder started in 4 of 14 runs.
- The fix changed the Architect's actions (reproduction experiments 43% -> 24% of its tokens; reading 50% -> 58%,
  git history 3% -> 10%) but not the outcome. The main finding is therefore not an artifact of the prompt bug: a
  handoff instruction alone does not make the Architect stop.
- Decision proposed: first improvement = budget-aware handoff (enforced per-role budget shares). `docs/diagnosis.md`
  updated to v2.
- Spend so far: $24.02.

## 2026-12-02 P5 Improvement 1: budget-aware handoff
- Why: the v2 diagnosis (`docs/diagnosis.md`) shows the Architect never handing off in 10 of 11 failed baseline runs,
  and a prompt instruction to hand off did not change that. The framework, not the prompt, has to enforce it.
- Design (`role_budget` flag, system `handoff`):
  - Each role turn gets `share(role) / (share(role) + shares of roles that can still follow)` of the remaining
    budget; shares Architect 0.35, Coder 0.35, Tester 0.30. Unused tokens flow to later roles, and the Tester's
    allowance leaves room for another fix round. Fresh 400k run: Architect 140k; Coder 140k if the Architect used
    its full share.
  - When a turn reaches its allowance, the framework appends a one-time request to finish now (`wrap_up` event).
  - If the next reply still does not finish, the framework ends the turn and hands off a summary of the agent's last
    notes, files read, and commands run (`forced_handoff` event).
  - Shares come from the three resolved pilot2 team runs (Coder never above 85k, Architect 66k to 153k); they were
    not tuned on the test split.
- Single and baseline are unaffected: prompt versions still `ae749257` and `ffc357b6` (pinned by tests). `handoff`
  prompt version `75fe7450`.
- Tests: 89 passed, 1 skipped. A role-aware fake model that, like the pilot Architect, never finishes shows the
  baseline starving the team and `handoff` forcing a handoff and fixing the bug; one that obeys the wrap-up is not
  forced; the allowance formula is checked on known values.
- Next: run `handoff` on the 14 dev issues, diagnose with the same rules, and choose the second improvement.

## 2026-12-02 Handoff on the dev split (pilot3)
- Command: `python -m mabench.run --split dev --systems handoff --budgets 400000 --exp results/pilot3 ...` then
  `python -m mabench.evaluate results/pilot3`. Code `3c8cf97`, prompt `75fe7450`, clean tree, 14 done, 0 errors, $8.21.
- Archive: `results/pilot3.tgz` sha256 `3ae50f639e201d81ec6bd067895ffaf328558ef30ff240ae2a0a76b496c8191a`;
  summaries in `reports/diagnose3/`.
- Result: **8/14 resolved** (single-file 7/7, multi-file 1/7), versus 3/14 for both single and baseline v2.
  The Coder started in 14/14 runs (baseline v2: 4/14). Mean tokens 352k, 67.9 LLM calls.
- New main failure: all 6 unresolved runs are multi-file and end with no source edit. The Coder spends its turns
  re-reading code: 90% of its reads in unresolved runs (98% in resolved runs) are files the Architect already read,
  and it uses 12.5 searches on average (3.9 in resolved runs), then is forced out without editing. The handoff passes
  conclusions but not the code context behind them.
- Secondary observations: in 3 resolved runs (11740, 13809, 16454) the Tester never confirmed a correct patch, adding
  fix rounds; forced-handoff summaries often contain no notes because the model rarely writes text alongside tool calls.
- Decision (Haotian): final `improved` = handoff + A+ + B.
  - A+ = case file (A) extended with code anchors: the Architect finishes with file and line ranges, and the framework
    attaches those excerpts to the case file so the Coder does not re-read them. Targets the observed re-reading.
  - B = verified tests with escalation, kept although no wrong-direction loops were observed yet: at the 800k budget
    the Coder will edit more and fix rounds become likelier, and lost root causes and futile loops are common failure
    modes of multi-agent systems in the literature. Ablations will show whether A+ and B help at each budget.
- Spend so far: $32.23 by our tracker (GCP credit page showed $8.36 used, likely billing lag or the 50% promotion;
  recheck on 12/3).

## 2026-12-02 A+ and the final improved team (no paid runs)
- Why: in pilot3 every unresolved `handoff` run was multi-file and the Coder spent its turns re-reading files the
  Architect had already read (90% of its reads), then was forced out without editing.
- A+ design (`code_anchors` flag, on top of the case file):
  - The Architect's finish JSON may include `anchors`: up to 3 `{file, start_line, end_line}`. The framework keeps
    source files only (not scratch, not `tests/`), clamps each to 60 lines, and drops duplicates.
  - If the Architect names none (for example a forced handoff, which is not JSON), its last 3 distinct source reads
    become the anchors (`source: reads`), so a forced handoff still passes code context on.
  - Each later task shows the anchored lines **as they are in the repository at the start of that turn**, numbered
    like `read_file` output, capped at 9000 characters in total. A second Coder round therefore sees its own earlier
    edit, not stale code.
- Final composition (`mabench/config.py`): `improved` = handoff + A + A+ + B. Ablations keep the handoff:
  `improved-no-A` = handoff + B, `improved-no-B` = handoff + A + A+. The earlier `improved` (A + B without handoff)
  was never run on paid data, so nothing is invalidated.
- Diagnosis additions (trace only, no prompt change, so `single`/`baseline`/`handoff` prompt versions are unchanged):
  - `patch_snapshot` event before every Tester turn (patch size, hash, files) → `tester_rounds`,
    `unchanged_patch_rounds` (futile loop: the Coder changed nothing), `empty_patch_rounds`.
  - `anchors` event → `anchor_files`, `anchor_gold_hit` (an anchor names a reference-fix file).
  - `escalations`, `passed_rejected`, `coder_reads`, `coder_reread_share` (Coder reads of files the Architect read),
    `coder_turns_off_plan` (Coder turns whose edits touch no file the Architect named or anchored).
  - `tester_false_fail`: the Tester never accepted a patch that the official tests resolve (seen in 3 pilot3 runs).
- Prompt versions: single `ae749257`, baseline `ffc357b6`, handoff `75fe7450` (unchanged, pinned by tests);
  improved `81ade0d0`, improved-no-A `a1b927dc`, improved-no-B `2aad4963`.
- Tests: 98 passed, 1 skipped. New `tests/test_anchors.py` covers anchor cleaning, the read fallback, excerpts that
  follow the current code across rounds, a Coder fixing the bug from the excerpt without any `read_file`, and the new
  metrics.
- Next: dev validation of `improved` at 400k (14 runs, about $8), compared with pilot3 on the new metrics.


## 2026-12-02 Commit `1bb4361` reworded
- The commit message of `1bb4361` ("Add code anchors to the case file and compose the final improved team") was
  reworded and force-pushed. Only the message changed: the code is identical.
- Runs in `results/pilot4` record `git_commit = 1bb4361`. That code is the commit on this branch whose tree is
  `d701ff0fd7430e686bb73ef99c44d18be50f198c`; check with `git rev-parse <commit>^{tree}`.

## 2026-12-02 Setup guide and sharded runs (no paid runs)
- Why: the test split (about 300 runs, about $185) is more than one $100 course credit, and one VM needs about a day.
  Each team member runs one third on their own GCP project and VM.
- `docs/gcp_setup.md`: full setup from redeeming the credit to running a shard (project, budget alert, NAT and IAP
  because the Columbia policy forbids public IPs, VM, Docker, gcloud configuration `genai-final`, checks, stopping).
- `--shard K/N` in `mabench.run`: issues are split round-robin within each category, so the parts are disjoint, cover
  every issue, and have the same single-/multi-file mix (test split: 18, 16, 16 issues). Each machine runs every system
  and budget on its own issues, so paired comparisons stay on one machine. Selection only; prompts and agent behavior
  are unchanged. Tests: 99 passed, 1 skipped.

## 2026-12-02 Dev validation of the final improved team (pilot4), interrupted
- Command: `python -m mabench.run --split dev --systems improved --budgets 400000 800000 --exp results/pilot4 ...`
  (code `1bb4361`, reworded as `6fc8e82`, same tree; prompt `81ade0d0`), cap $30.
- At 17:29 the VM's personal gcloud login expired (Columbia accounts require periodic re-authentication). The runner
  could no longer get an access token and 10 runs failed mid-way, all at 800k: `{'done': 18, 'error': 10}`, $12.77
  spent, of which the partial work of the 10 failed runs is lost. 400k: 14/14 finished; 800k: 4/14 finished.
- Fix (no code change): on the VM the gcloud configuration `genai-final` now uses the VM's default service account
  (`gcloud config set account <compute service account>`), which never needs re-authentication; verified with a test
  call. `docs/gcp_setup.md` step 7 now sets this up from the start. The 10 failed runs are rerun with the same command.
- Preliminary scores before the rerun: 400k 6/14 resolved (handoff in pilot3: 8/14); the 4 finished 800k runs all
  resolved. To be analyzed once all 28 runs are done.

## 2026-12-02 pilot4 results (improved = handoff + A + A+ + B, dev, 400k and 800k)
- Rerun of the 10 failed 800k runs with the service account: `{'skipped': 18, 'done': 10}`, total $21.00 for pilot4.
- Resolved: **400k 6/14** (single-file 6/7, multi-file 0/7); **800k 8/14** (single-file 6/7, multi-file 2/7).
  For comparison, `handoff` at 400k (pilot3): 8/14 (7/7, 1/7). With 14 issues a difference of 2 is within noise.
- Localization is not the bottleneck: in 28/28 runs an Architect anchor names a file of the reference fix.
- The Coder still does not edit on multi-file issues. In the failed multi-file runs it makes **no edit attempt at
  all** and spends its share re-investigating: about 15 to 30 reads and searches plus test and shell commands, then is
  forced out. A+ lowered Coder reads (failed multi-file runs: pilot3 11 to 19, pilot4 400k 5 to 13) but did not make
  the Coder edit.
- B: no escalation fired in any of the 28 runs. A Tester `passed=true` was rejected for lack of a passing
  reproduction script in 5 runs; in 3 of them the patch was already correct (11740 and 13809 at 400k, 16454 at 800k).
  In 16454 at 800k the extra rounds after the rejected pass ended in a regression (the 400k run had resolved it).
- Tester rounds on an empty patch: in 7 of 8 failed 400k runs the Tester ran a second time on the same, empty patch.
- At 800k the step limit binds: 7 of 14 runs stopped at `max_steps` (80 LLM calls) before the token budget. The 800k
  level would partly measure the step cap rather than the budget.
- At 800k the Architect uses its whole share (about 300k) although localization is already right at 400k.

## 2026-12-02 Pre-freeze changes from pilot4 (no paid runs)
- Decision (Haotian): two budget levels (400k, 800k); apply the three changes below, validate on dev, then freeze.
- **Step limit scales with the budget** (all systems): `max_steps` = 80 per 400k tokens, at least 80. Runs at or below
  400k are unchanged (80); 800k gets 160. Each result now records `max_steps`. Reason: 7 of 14 pilot4 runs at 800k
  stopped at 80 LLM calls before the token budget.
- **Edit checkpoint** (`edit_checkpoint` flag, part of improvement 2 with the case file and anchors): when a Coder
  turn has used 40% of its allowance without a source edit, the framework tells it once to make its best edit now
  (`edit_nudge` event). Reason: in the failed multi-file pilot4 runs the Coder never attempted an edit.
- **B revised:** `passed=true` is accepted if the Tester's last run of the relevant tests *or* of a scratch
  reproduction script exited 0 (was: a reproduction script only, which rejected 3 correct patches). A round whose patch
  is empty skips the Tester, hands the Coder an explicit "nothing to test, implement the fix" note, and counts as a
  failed round, so two empty rounds escalate to the Architect (`tester_skipped` event). Reason: in 7 of 8 failed 400k
  runs the Tester spent a turn on an empty patch.
- Grouping for the report: improvement 1 = handoff (problem: the Architect does not hand off); improvement 2 = case
  file + code anchors + edit checkpoint (problem: the Coder does not act on the handoff); B = evidence-based acceptance
  and escalation, kept only if dev validation shows no harm. Ablations: `handoff`, `improved-no-A`, `improved-no-B`.
- Prompt versions: single `ae749257`, baseline `ffc357b6`, handoff `75fe7450` (unchanged, pinned); improved `06097661`,
  improved-no-A `46408b7e`, improved-no-B `a7ccc07c`. Tests: 107 passed, 1 skipped (new `tests/test_checkpoints.py`).
- Next: dev validation of `improved` at 400k (pilot5), compared with pilot3 (handoff) and pilot4.


## 2026-12-02 Related-work search and project positioning
- Notes in `docs/related_work.md` (abstract-level; numbers to be checked against the papers before citing).
- Equal-budget single vs multi-agent comparisons exist (Tran & Kiela on reasoning; "At Equal Inference Cost" on
  WebShop/ALFWorld; Kim et al. on several benchmarks including a 20-issue SWE-bench Verified subset, where every
  multi-agent architecture was slightly worse). A meta-analysis (PACE) notes such comparisons are rare. MAST
  (Cemri et al.) classifies multi-agent failures and finds coordination, not individual agents, is the main cause.
- Positioning: our equal-budget result agrees with this work and is not claimed as new. Our contribution is the
  diagnosis of where a role-based coding team loses, the finding that prompt instructions do not fix it while
  framework enforcement does, and per-role budget enforcement, which the search did not find in prior work.
- pilot5 (`improved` and `improved-no-B`, dev, 400k) started 20:13 on code `11673ac`; results pending.

## 2026-12-02 Date correction
- The seven entries above from "A+ and the final improved team" onward were first written with the date 2026-12-03;
  all of that work happened on 2026-12-02 (see the commit timestamps). The headings were corrected.

## 2026-12-02 pilot5 results: improved vs improved-no-B (dev, 400k)
- Code `11673ac`, prompt versions improved `06097661`, improved-no-B `a7ccc07c`; 28 runs, 0 errors, $16.75.
  Results copied to `results/pilot5` (sha256 of the tarball checked on both sides).
- Resolved: improved 6/14 (single 6/7, multi 0/7); improved-no-B 6/14 (6/7, 0/7), the same six issues.
  For comparison at 400k: handoff (pilot3) 8/14 (7/7, 1/7); improved before the checkpoint (pilot4) 6/14 (6/7, 0/7).
- Edit checkpoint: fired in most runs (1.8 nudges per run) but did not change behavior on multi-file issues; the
  Coder still made no source edit in 5/7 (improved) and 4/7 (improved-no-B) of them. Example 13121: the Architect
  used its share without calling `finish` (forced handoff, no notes), and after each nudge the Coder kept searching
  and reading the same files until its share ran out. Primary failures of unresolved runs: no_source_edit 6 / 5,
  wrong_fix 1 / 2, incomplete_fix 1 / 1.
- B: no harm on dev. No correct patch was rejected (passed_rejected 0, was 3 in pilot4); empty patches skipped the
  Tester 13 times and escalation fired 9 times, but this did not change any outcome.
- Issue-level differences between handoff and improved are 2 issues (13512 multi, 16454 single) on 14; on this sample
  improvement 2 shows no gain over handoff.
- Decision (per the rule set before pilot5: still empty patches → freeze; B kept if no harm): freeze `improved` as is,
  with B. No further mechanism changes. The remaining multi-file failure is reported as a limit: the team localizes the
  right files (anchors name a gold file in 27/28 runs) but does not produce an edit.

## 2026-12-02 Edit lock: the checkpoint is enforced, not only stated (one last change before the freeze)
- Reason: in pilot5 the edit checkpoint was a message only, and after it the Coder kept searching and reading (e.g.
  13121). That is the same pattern as before the handoff fix: a prompt instruction does not change behavior. So the
  decision above to freeze is replaced by one last change, after which the design is frozen whatever pilot6 shows.
- Change (`edit_checkpoint` flag, Coder only): after the checkpoint (40% of the turn's share without a source edit) and
  until the first source edit, the framework refuses `search`, `run_command` and `read_file` outside the anchored
  files and the files the Coder already read in that turn; `edit_file` and `finish` still work. Each refusal repeats the
  rule and is traced as `edit_lock_refused`; diagnosis gains `lock_refusals`. After the first edit all tools work again.
- Tool schemas are unchanged (same list for every system). Prompt versions: improved `5116331a`, improved-no-B
  `9d53edf5`; single, baseline, handoff, improved-no-A unchanged. Tests: 109 passed, 1 skipped.
- Next: pilot6 = `improved` on dev at 400k (14 runs), compared with pilot5 and pilot3 (handoff).

## 2026-12-02 pilot6 results: improved with the edit lock (dev, 400k)
- Code: the edit-lock commit after `11673ac` (prompt version improved `5116331a`); 14 runs, 0 errors, $8.38. Results
  copied to `results/pilot6` (sha256 of the tarball checked on both sides).
- Resolved 8/14: single 7/7, multi 1/7. pilot5 (same design without the lock) 6/14 (6/7, 0/7); handoff (pilot3)
  8/14 (7/7, 1/7). 13121 (multi) is resolved for the first time by any system; 13512, which handoff resolved, is not.
- Mechanism: the Coder made a source edit in 7/7 multi-file runs (pilot5: 2/7, handoff: 1/7). Failure labels of the 6
  unresolved runs moved from "no edit" to "edit not good enough": incomplete_fix 3, wrong_fix 1, wrong_location 1,
  no_source_edit 1 (15563: edited, final patch did not change source).
- The lock itself refused only 2 calls (13344); 22 checkpoints fired. The new checkpoint message states the lock, so
  most Coders edited without hitting it. The message-only checkpoint in pilot5 did not have this effect, so the
  difference is the lock and its message together; we cannot separate the two with these runs.
- Tester: in 5 of the 8 resolved runs the Tester did not accept the patch (tester_false_fail 0.36); this costs extra
  rounds but did not change outcomes. No false passes.
- Caveat: 14 issues, one run each; the gain over pilot5 is 2 issues and the result equals handoff. Dev shows the
  mechanism works (edits happen); whether it improves resolve rate is for the test split.
- Decision (rule set before pilot6: multi-file edits ≥ 5/7 and more resolved → keep): keep the edit lock and freeze
  `improved` as is. No further design changes.

## 2026-12-02 B diagnosed again and the verdict lock added (pilot7 planned)
- The earlier reading that the Tester is "too strict" was wrong. Per Tester turn, most non-passing verdicts on
  correct patches were forced handoffs: the Tester used its share without calling `finish`, mostly while debugging
  reproduction scripts that failed on Django setup (settings module, PYTHONPATH). Forced Tester turns: handoff
  (pilot3) 4/21 = 19%, improved-no-B (pilot5) 7/20, improved (pilot5) 5/12, improved (pilot4) 11/16, improved (pilot6)
  8/13 = 62%. B's acceptance and escalation act only on verdicts, so with most turns forced B had nothing to act on.
- "Relevant existing tests exit 0" is not a reliable oracle: offline on pilots 3–6 it also holds for wrong patches
  (e.g. 13344, 13512, 11885), because the existing tests do not cover the bug. So loosening or tightening acceptance
  alone cannot fix B.
- Change (B, `escalate` flag, Tester only): verdict lock. After 60% of a Tester turn's allowance
  (`verdict_lock_share`), the framework allows only `finish` and `run_command` for evidence (test runners, or Python
  running a test file or an existing script under scratch); reads, searches, writes and other commands are refused
  (`verdict_nudge`, `verdict_lock_refused`; diagnosis gains `verdict_nudges`, `verdict_refusals`).
- Fix: the evidence check moved to `tools.is_evidence` and now requires a command that runs something; `mkdir`/`cat`
  of a scratch or test file no longer count (they did before). `python -m django test` counts.
- Prompt versions: improved `58492d3e`, improved-no-A `c3825fdc` (has B); others unchanged. Tests: 111 passed, 1
  skipped.
- Rule set before pilot7 (`improved`, dev, 400k): keep if forced Tester turns fall clearly (below about 30%) and
  resolved is not below pilot6 (8/14); otherwise revert to the pilot6 version. Then freeze either way.

## 2026-12-02 pilot7 results: verdict lock (dev, 400k), and no-op edits under the edit lock
- Code `cd7c5df`, prompt version improved `58492d3e`; 14 runs, 0 errors, $8.16. Results copied to `results/pilot7`
  (sha256 checked).
- Resolved 8/14 (single 7/7, multi 1/7: 13512 instead of 13121). Same total as pilot6 and handoff.
- B (verdict lock), pilot6 → pilot7: forced Tester turns 8/13 (62%) → 5/13 (38%); Tester passed in 3 → 6 runs, all 6
  correct (tester_false_pass 0); correct patches not accepted (tester_false_fail) 5 → 2 runs. The lock fired 10 times
  and refused 6 calls. The pre-set target (forced below about 30%) was narrowly missed; resolved did not fall. We keep
  the verdict lock because its purpose, a verdict instead of a forced handoff, clearly improved with no false passes;
  this is a judgment against a missed threshold and is reported as such.
- New finding (A, edit lock): Coders satisfy the lock with no-op edits (`old_text` identical to `new_text`), which the
  framework counted as a source edit and which lifted the lock. No-op edits: 0 of 46 Coder edits in pilots 3–5
  before a checkpoint; after the checkpoint 7/23 (pilot6) and 7/27 (pilot7). In pilot7, 4 multi-file runs ended with
  an empty patch partly because of this (11885, 13121, 15563, 16315).
- Correction to the pilot6 entry: "the Coder made a source edit in 7/7 multi-file runs" counted no-op edits; by the
  final patch, 6/7 multi-file runs changed source (pilot5: 2/7).

## 2026-12-02 No-op edits no longer lift the edit lock (pilot8 planned)
- Bug fix to the edit lock, not a new mechanism: under the edit checkpoint, an `edit_file` call whose `old_text`
  equals `new_text` is refused with a message that it changes nothing, does not count as a source edit, and does not
  lift the lock (`edit_lock_refused` with `noop=true`). Systems without the checkpoint are unchanged.
- `mabench.run --category single|multi` runs one category only.
- Prompt versions: improved `ce67a8c8`, improved-no-B `e7dcc7a6`; others unchanged. Tests: 112 passed, 1 skipped.
- pilot8 = `improved`, dev, multi-file issues only (7 runs, 400k): the lock fires almost only there and single-file
  issues are 7/7. Compared with pilot6 and pilot7 on the same 7 issues: final patches that change source, no-op edits
  (should be refused, none counted), resolved. Then freeze.

## 2026-12-02 pilot8 results (multi-file dev issues, 400k) and design freeze
- Code `8015b8c`, prompt version improved `ce67a8c8`; 7 runs, 0 errors, $4.38. Results copied to `results/pilot8`
  (sha256 checked).
- Resolved 2/7 multi-file issues (13512, 16315); every earlier system resolved at most 1/7 (handoff 13512, pilot6
  13121, pilot7 13512). 16315 is resolved for the first time.
- No-op edits: 6 refused, 0 counted as edits (pilot6: 5 counted, pilot7: 6 counted). Final patches that change
  source: 4/7 (pilot6 6/7, pilot7 3/7); in 13121 and 15563 the Coder was refused a no-op edit and then made no real
  edit, so the patch stayed empty.
- Tester: 6 turns, 1 forced (pilot6 3/5, pilot7 3/5 on these issues); passed 3, of which 1 wrong (16631, wrong_fix):
  the first false pass since pilot5.
- Caveat: 7 issues, one run each; single-file issues were not rerun (pilot7: 7/7, and the fix does not act before the
  checkpoint, which rarely fires there).
- Decision: freeze this version (`8015b8c`, improved `ce67a8c8`) for the test split. No further design changes.

## 2026-12-02 Test-split plan, analysis plan and tag `v3-frozen`
- System code and prompts are unchanged since `8015b8c` (prompt versions single `ae749257`, baseline `ffc357b6`,
  handoff `75fe7450`, improved `ce67a8c8`, improved-no-A `c3825fdc`, improved-no-B `e7dcc7a6`, rechecked).
  Added tools that do not touch the systems: `scripts/run_phase.sh` (one phase on given shards; refuses any checkout
  other than `v3-frozen`), `mabench.progress`, `mabench.merge` (combines the three people's folders, refuses mixed
  commits, prompt versions, duplicate runs or unscored folders), and `primary_tests` in `mabench.analysis`.
  Tests: 119 passed, 1 skipped.
- `docs/analysis_plan.md` pre-registers the primary comparisons (improved vs baseline and vs single on resolved rate,
  improved vs baseline on tokens; per budget, Holm over the family), exclusions, secondary metrics and limits.
- `docs/test_runs.md`: credit is ~$235 in all (Zhenjie ~$100, Luke ~$100, Haotian ~$35), not enough for 3 systems ×
  50 issues × 2 budgets plus ablations (~$286). Order chosen so the proposal's commitments come first: phase 1 main
  systems at 400k on all 50 (~$83); phase 2 ablations improved-no-A and improved-no-B at 400k on the 25 multi-file
  issues (~$30); phase 3 main systems at 800k on multi-file (~$71); phase 4 main systems at 800k on single-file until
  each person's cap (90 / 90 / 30). Noise check on dev and the `handoff` system on test are dropped for credit and
  listed as limits.
- Tagged `v3-frozen` on the commit that adds these files. All test-split runs must come from that tag.

## 2026-12-03 Luke's test-split results received
- Branch `ll3945/runs` (commit `2dcd230`), `runs/luke/final_luke.tgz`, sha256
  `cc475fb6319ce742f6bd6e0c8ff10f675da702e27a486f6f3245e83ebb2647ab` (checked). Unpacked to `results/final_luke`.
- `mabench.merge` check passed: all 136 runs from commit `852b4fc` (`v3-frozen`) with the frozen prompt versions,
  0 failed runs, all scored. Spend $86.47 of the $90 cap; runs 2026-12-03 02:54–07:36 UTC.
- Done: phase 1 (20 issues × 3 systems), phase 2 (14 multi-file issues × 2 ablations), phase 3 (10 multi-file issues ×
  3 systems). Phase 4 stopped at the cap: single 10, baseline 5, improved 3 single-file issues, so only 3 are paired;
  the runner starts systems in order, so the cap cuts the later systems first.
- Measured cost per run: 400k $0.49–0.62 (estimate $0.55), 800k $0.77–0.85 (estimate $0.95).
- Not analyzed yet beyond counts; the comparison waits for all three people's results.

## 2026-12-03 Haotian's test-split results received
- Run on `mabench-vm` from `v3-frozen`, 2026-12-04 00:30–01:38 UTC. Archive `results/final_haotian.tgz`, sha256
  `e0d46bb6226de72efdf9e2deca469bec08500ca25741704ac5540eb93fd1a148` (same on the VM and the laptop). Unpacked to
  `results/final_haotian`.
- 42 runs, 0 failed, all scored, $26.52 of the $30 cap. Phase 1 (8 issues × 3 systems) and phase 3 (4 multi-file
  issues × 3 systems) complete; phase 4 stopped at the cap with single 4, baseline 2, improved 0 single-file issues.
- `mabench.merge` of Luke's and Haotian's folders passed: 178 runs, one commit (`852b4fc`), frozen prompt versions,
  $112.99 in all. Interim counts only; the analysis waits for Zhenjie's shards.

## 2026-12-04 Zhenjie's results received; all three merged; first full analysis
- Branch `zz3558/runs` (commit `10c5b79`), `runs/zhenjie/final_zhenjie.tgz`, sha256
  `c9e29de100d5de5abe98568abbe991e2bf0b7e37b2c1f9ba22dd9fff8427d345` (checked). Unpacked to `results/final_zhenjie`.
  137 finished, 8 failed, $86.47 (spend log differs from Luke's; both stopped just under the $90 cap).
- The 8 failed runs are all Vertex HTTP 429 (rate limit) at 800k: baseline 14122, 15695; improved 11087, 14011,
  15695; single 11087, 14122, 15695. All but 14011 (multi-file) are phase-4 single-file runs. Not rerun (Zhenjie's
  cap is reached); per the analysis plan they are left out of comparisons at 800k for those issues.
- `python -m mabench.merge results/final_zhenjie results/final_luke results/final_haotian --out results/final`:
  315 runs, one commit `852b4fc`, frozen prompt versions, spend $199.46 in all.
- Primary tests (`results/final/analysis/primary_tests.csv`, Holm over the 6 pre-registered tests):

  | Budget | Comparison | n | Rates | Discordant | p | p (Holm) |
  |---|---|---|---|---|---|---|
  | 400k | improved vs baseline, resolved | 50 | 48% vs 34% | 7–0 | 0.016 | 0.063 |
  | 400k | improved vs single, resolved | 50 | 48% vs 42% | 4–1 | 0.375 | 0.750 |
  | 400k | improved vs baseline, tokens | 50 | median 364k vs 402k | | <0.001 | <0.001 |
  | 800k | improved vs baseline, resolved | 30 | 53% vs 40% | 4–0 | 0.125 | 0.375 |
  | 800k | improved vs single, resolved | 30 | 53% vs 47% | 3–1 | 0.625 | 0.750 |
  | 800k | improved vs baseline, tokens | 30 | median 664k vs 800k | | <0.001 | 0.004 |

  improved never loses an issue to baseline at either budget. The resolved-rate difference is significant before
  but not after the pre-registered Holm correction; the report says so.
- By category at 400k: single-file improved 15/25, single 13, baseline 9 (improved vs baseline 6–0); multi-file
  improved 9/25, single 8, baseline 8.
- Ablation, 25 multi-file issues at 400k: improved 9, no-A 8, no-B 11 (improved vs no-B 1–3, p = 0.63). Without A,
  real source edits drop from 92% to 48% and "no source edit" failures rise from 2 to 13. B: Tester false passes
  16% with B vs 8% without, no gain in resolved issues.
- Cost at 400k (50 issues): $ per resolved issue improved $1.16, single $1.15, baseline $1.44. improved uses fewer
  tokens but more dollars per run (median $0.58 vs $0.49) because its cache hit share is 14% vs 34–37%.
- Failures of unresolved runs at 400k: baseline 28 of 33 are "Architect used the budget"; improved has none, and its
  failures are mostly incomplete or wrong fixes; single mostly makes no source edit (22 of 29).

## 2026-12-06: Demo viewer for the final presentation

- After the freeze, only the demo changed; no system, prompt or analysis code. `FakeLLM` and `run_sample` gained an
  optional per-call `delay` (default 0, so tests and earlier runs behave the same) so a scripted run can be watched.
- `mabench/demo.py` and `demo.html` rewritten: replay of recorded runs side by side on a shared token clock (role
  budget bars, share markers, forced handoffs, edits, test results, final patch, official verdict), a **Run live**
  button that runs the real framework on the scripted sample bug in the background, and several results folders at
  once. The viewer needs only the standard library.
- `demo/runs` bundles what the demo reads, built with `python -m mabench.demo --export results/final`: all 315
  `result.json`, `resolved.json`, and the traces of the four showcase bugs in `demo/showcase.json` (28 traces,
  2.8 MB): django-14122 (win), django-12406 (Tester false pass), django-12155 at 800k (more budget does not help
  the baseline), django-14315 (the one bug only the single agent solved at 400k). Checked for private data.
- `tests/test_demo.py`: data access, path safety, verdicts, the bundle reproduces 24/21/17 of 50 at 400k, and a
  server smoke test that starts the live run. Suite: 126 passed, 1 skipped.
- Demo script with timings and fallbacks: `docs/demo_script.md`.
- Added a live official check: the button runs `swebench.harness.run_evaluation` on one recorded patch in the
  background (`Grade` in `mabench/demo.py`) and shows the harness steps and the FAIL_TO_PASS and PASS_TO_PASS counts.
  New showcase bug django-11532 (gold patch touches 5 files; baseline empty patch; improved edits 2 files). On the
  arm64 laptop with the x86_64 image under emulation, three checks of recorded patches (single, improved, improved
  offline) each took 27 to 29 seconds and all gave resolved, 1/1 FAIL_TO_PASS and 148/148 PASS_TO_PASS, matching
  `resolved.json`. Bundle rebuilt: 315 results, 36 traces, 3.2 MB.
- **Run live** now replays django-11532 (`mabench/replay.py`): the real framework runs again in the official image
  with `ReplayLLM`, which returns each recorded reply with its recorded token counts. Long tool arguments are stored
  shortened in traces (300 characters); this only affected scratch files, never source edits (checked). The improved
  run's scratch script is recovered from the Tester's `cat` output; two baseline scratch edits and one command could
  not be and fail in the replay. Three systems in parallel took 26 seconds with no delay (about 40 with the 0.3 s
  per call used on screen). Compared with the recorded traces: same event kinds and roles in order for all three,
  same tokens (420,685 / 418,675 / 399,741), same patches, same tool success except the one baseline scratch edit.
  The live improved patch then scored resolved with the official harness (1/1, 148/148). Suite: 131 passed,
  1 skipped.
