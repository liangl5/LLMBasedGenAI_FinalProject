# Diagnosing and Improving Multi-Agent Coding Teams Under a Fixed Token Budget

COMSE6998-007 LLM-Based Generative AI, Fall 2026, Columbia University.
Zhenjie Zhu (zz3558), Haotian Lei (hl3945), Luke Liang (ll3945).

Do multi-agent coding teams beat one agent when both get the **same token budget**? If not, why not, and can the
framework fix it? This repository contains `mabench`, a harness that runs a single agent and Architect → Coder → Tester
teams on real Django bugs from SWE-bench Verified. Every prompt, handoff and retry is charged to one shared token
budget, and each run is scored with the official SWE-bench harness.

**Final report:** [paper/report.pdf](paper/report.pdf) (LaTeX source in [paper/](paper/)).

## Results in one table

50 held-out Django issues (25 single-file, 25 multi-file), Gemini 3.8 Flash, 315 runs, $199 of API spend, code frozen
at tag `v3-frozen`, with the analysis pre-registered in `docs/analysis_plan.md`.

| System | 400k, all 50 | 400k single-file | 400k multi-file | 800k, 30 paired | $ per resolved (400k) |
|---|---|---|---|---|---|
| `single` | 21 (42%) | 13 | 8 | 14 (47%) | $1.15 |
| `baseline` | 17 (34%) | 9 | 8 | 12 (40%) | $1.44 |
| `improved` | **24 (48%)** | **15** | **9** | **16 (53%)** | $1.16 |

- **Why the baseline team loses:** its Architect never hands off. At 400k, 28 of its 33 failures are "Architect used
  the whole budget". Telling it to hand off in the prompt did not help.
- **What fixes it:** budget shares and a case file that the framework enforces. The improved team solves 7 issues that
  the baseline misses and loses none to it. The paired test gives p = 0.016, which becomes 0.063 after the
  pre-registered Holm correction. It also uses fewer tokens: median 364k vs 402k, p < 0.001.
- **What does not help:** having the Tester verify the fix with the same model and only the existing tests (improvement
  B).

## The systems

| System | Design |
|---|---|
| `single` | One agent in a tool loop with context compaction |
| `baseline` | Architect → Coder → Tester with free-form handoffs |
| `improved` | The team with three changes, all enforced by the framework (below) |
| `improved-no-A`, `improved-no-B` | Ablations: each drops one change group and keeps the budget shares |
| `handoff` | Budget shares only (used during development) |

1. **Budget-aware handoff:** each role turn gets an enforced share of the remaining budget: Architect 35%, Coder 35%,
   Tester 30%. Unused tokens flow forward. When a role uses up its share, the framework hands off for it.
2. **A, case file, code anchors and edit lock:** a shared record holds the root cause, the files inspected and every
   fix attempt. The Architect's code locations are copied into the Coder's task. If the Coder has used 40% of its
   share without editing, it may only edit until it makes a real edit.
3. **B, verified tests and escalation:** a Tester pass counts only if the tests actually ran and exited 0. After two
   failed rounds the team goes back to the Architect.

All systems share the model, tools, step limit (80 LLM calls per 400k tokens) and budget.

## Branches

| Branch | What it holds |
|---|---|
| `main` | Everything in one place: the final code (the frozen experiment code plus the demo added after the freeze), the final report (`paper/`), the analysis notebook (`notebooks/`), the demo bundle (`demo/`) and all documentation. The systems on `main` are identical to tag `v3-frozen`; only the demo files (`mabench/demo.py`, `demo.html`, `replay.py`, a `delay` option in `FakeLLM`) changed after the freeze. |
| `hl3945/improvements` | Development history (Haotian), merged into `main`: diagnosis, the three improvements, ablation systems, fairness fixes, analysis and merge tools. Its documentation is on `main` too: `docs/experiment_log.md` (every decision and its cost), `docs/diagnosis.md`, `docs/analysis_plan.md`, `docs/test_runs.md`, `docs/gcp_setup.md`, `docs/related_work.md`. Tag **`v3-frozen`** (commit `852b4fc`) on this branch is the exact code behind every test result. |
| `zz3558/runs` | Zhenjie's test-split results: shards 1 2 3 7, 145 runs (137 finished, 8 lost to API rate limits), $86.47. `runs/zhenjie/final_zhenjie.tgz` with its SHA-256. |
| `ll3945/runs` | Luke's test-split results: shards 4 5 6 8, plus the phase 2 ablations for shards 9 and 10; 136 runs, $86.47. `runs/luke/final_luke.tgz` with its SHA-256. |
| `hl3945/runs` | Haotian's test-split results: shards 9 10, 42 runs, $26.52. `runs/haotian/final_haotian.tgz` with its SHA-256. |

Each `*/runs` branch is `v3-frozen` plus one commit that adds the archived results. Together they hold all 315 runs, and all three are merged into `main`, so `runs/` on `main` has every archive.

## Step-by-step tutorial

### 1. Install (about 5 minutes, no cost)

Requires Python 3.10+ and Git. Docker (x86-64) is needed only for real runs. On Windows, run Docker inside WSL2.

```bash
git clone https://github.com/liangl5/LLMBasedGenAI_FinalProject.git
cd LLMBasedGenAI_FinalProject
python -m venv .venv
source .venv/bin/activate         # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest                            # all offline tests pass, the Docker test is skipped
```

`main` runs everything below. To run the exact code behind the results, use `git checkout v3-frozen` (paid runs
refuse any other commit).

Optional real-container test (downloads a 2.9 GB image, makes no LLM calls):

```bash
MABENCH_DOCKER=docker pytest tests/test_docker_integration.py
# Windows: $env:MABENCH_DOCKER = "wsl -d Ubuntu-20.04 --exec docker"
```

### 2. Try the demo at no cost

```bash
python -m mabench.demo
```

Open <http://127.0.0.1:8765>. The viewer needs only the Python standard library and works offline.

- **Replay:** picks one of five showcase bugs from the test split (`demo/showcase.json`) and replays the recorded
  runs of the single agent, the baseline team and the improved team side by side on a shared token clock: role
  budgets, forced handoffs, edits, test runs, the final patch and the official SWE-bench verdict. Every number on
  the page is read from the trace, result and verdict files in `demo/runs`; nothing is hard-coded.
- **Run live:** runs the real framework again on a harder bug (django-11532, gold fix in 5 files) inside its
  official Docker image, one thread per system. Every search, edit and test command runs now; only the model is
  replaced by the replies it gave in the recorded run (`mabench/replay.py`), so there are no model calls and no cost.
  It needs `pip install -e ".[eval]"`, Docker and the issue's image; `--live-sample` uses a tiny scripted bug instead.
- **Check this patch with the official tests now:** runs the official SWE-bench harness on a recorded patch
  (about 30 seconds for django-11532 on an M-series Mac) and reproduces the recorded verdict.
- `python -m mabench.demo results/final` shows every run of the merged experiment (after step 3).
- Keys: <kbd>Space</kbd> play or pause, <kbd>R</kbd> replay, <kbd>E</kbd> jump to the result. The 4-minute demo
  script is in `docs/demo_script.md`.

### 3. Reproduce every table and figure from the archived results (no cost, no Docker)

```bash
# The three archives are already in runs/ on main.
mkdir -p results
for n in zhenjie luke haotian; do
  sha256sum -c <(sed "s#  #  runs/$n/#" runs/$n/final_$n.tgz.sha256)   # verify the archive
  mkdir -p tmp_$n && tar xzf runs/$n/final_$n.tgz -C tmp_$n && mv tmp_$n/final results/final_$n && rmdir tmp_$n
done
python -m mabench.merge results/final_zhenjie results/final_luke results/final_haotian --out results/final
python -m mabench.analysis results/final    # primary_tests.csv, summary.csv, paired_tests.csv, figures
python -m mabench.diagnose results/final    # per-run mechanism metrics and failure labels
```

`mabench.merge` refuses runs from different commits or prompt versions, and duplicate runs. It should print
`315 runs from 3 folders, commit 852b4fc..., spend $199.46`. The outputs are in `results/final/analysis/`.
`results/` is git-ignored. On Windows, `tar` is built in; run the loop in Git Bash or WSL.

### 3b. Explore the results in the notebook (no cost)

After step 3, open `notebooks/results_analysis.ipynb` (`pip install jupyter`, then `jupyter lab`). It rebuilds every
table and number in the report from `results/final`: resolved counts, the six pre-registered tests, failure labels,
process metrics (latency, tool calls, repeated reads, lost hypotheses), the ablation, cost per resolved issue and the
two case studies. A copy with outputs is committed, so it can also be read on GitHub without running it.

### 4. Get the dataset (only for new runs)

```bash
mkdir -p data
curl -L -o data/swebench_verified.parquet \
  "https://huggingface.co/api/datasets/princeton-nlp/SWE-bench_Verified/parquet/default/test/0.parquet"
python -m mabench.dataset   # rebuilds data/manifest.json (already committed)
```

The manifest holds 14 development issues and 50 test issues, chosen by a hash of the issue ID. Design decisions use
`dev` only.

### 5. Set up Google Cloud (only for paid runs)

Follow `docs/gcp_setup.md` (on `v3-frozen`). It covers redeeming the course credit, the project and budget alert,
Vertex AI, a VM with no public IP (IAP for SSH, Cloud NAT for outbound traffic), Docker, the gcloud configuration
`genai-final`, and the checks to run before spending anything.

### 6. Run experiments (paid)

Paid runs are locked by default. A run needs `--paid`, a dollar cap, token prices, `MABENCH_CREDIT_CONFIRMED=1`,
`MABENCH_PROJECT=<your project id>` and a clean checkout. Every result records its commit and prompt version.
Without `--paid`, the command only prints the run count and the worst-case cost.

```bash
# Preview: prints run count and worst-case cost, makes no calls
python -m mabench.run --split dev --systems single baseline improved --budgets 400000 --exp results/pilot \
  --usd-in 1.50 --usd-out 7.50

# A development run
export MABENCH_CREDIT_CONFIRMED=1 MABENCH_PROJECT=<project-id>
python -m mabench.run --split dev --systems single baseline improved --budgets 400000 --exp results/pilot \
  --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap 20 --paid --docker docker --workers 4
python -m mabench.evaluate results/pilot     # official SWE-bench scoring (Linux/WSL, pip install -e ".[eval]")
python -m mabench.diagnose results/pilot

# The test split, as we ran it: one phase on your shards with your cap (docs/test_runs.md)
bash scripts/run_phase.sh 1 "4 5 6 8" 90     # runs, scores, prints progress; refuses any commit but v3-frozen
python -m mabench.progress results/final     # finished / failed / resolved per system and budget, spend
```

A rerun skips finished issues and retries failed ones. Spending is logged per LLM call in `spend.jsonl`, so the cap
holds across restarts. A run costs about $0.55 at 400k and $0.80 at 800k.

### 7. Statistics

Resolved rates are compared on the same issues with exact McNemar tests, and token use with Wilcoxon signed-rank
tests. The six pre-registered primary tests are Holm-corrected (`docs/analysis_plan.md`).

## Engineering notes

### Error handling

- **API errors:** Vertex calls retry HTTP 429 and 5xx errors and dropped connections up to 6 times with exponential
  backoff, and refresh an expired token once (`mabench/llm.py`).
- **One failure never stops a batch:** if a run fails, its error is written to `error.json` and the other runs go on.
  Rerunning the same command retries only the failed runs (`mabench/run.py`).
- **Crash-safe results:** `result.json` is written atomically, so a crash cannot leave a half-written result that
  looks finished.
- **Spending:** every LLM call is logged to `spend.jsonl`, and the dollar cap counts past spending across restarts.
  Before a run starts, its worst-case cost is reserved, so parallel runs cannot overshoot the cap
  (`mabench/budget.py`). Paid calls are locked unless the credit, the GCP project and a clean checkout are confirmed.
- **Agent sandbox:** every command has a timeout (300 s), tool outputs are cut to 6,000 characters, and the
  agents' own test scripts go to a scratch folder that is never part of the patch (`mabench/sandbox.py`, `tools.py`).
- **Merging results:** `mabench.merge` refuses runs from different commits or prompt versions, duplicate runs,
  unscored folders and dirty checkouts.

### Performance and cost

- **Parallel runs:** `--workers N` runs issues in parallel threads, and `--shard` splits the test set across
  machines. Finished runs are skipped on a rerun, so nothing is paid twice.
- **Smaller prompts:** only the last 3 tool outputs stay in full (older ones become a one-line note), and long
  histories are compacted (`mabench/agent.py`). This keeps prompts short and the token count low for every system.
- **Prompt caching:** cached input tokens are recorded per call and priced at their lower rate, so cost per issue is
  measured exactly (Section "Cost" of the report).
- **Result:** the improved team needs a median of 364k tokens per issue against 402k for the baseline team (p < 0.001),
  and $1.16 per resolved issue against $1.44.

### Tests

`pytest` runs 131 offline tests in about 15 seconds, with no API calls and no Docker.

- **Unit tests:** budget ledger and role shares, handoffs, case file and code anchors, edit and verdict locks,
  fairness rules (pinned prompt hashes, same tools and budget line for every system), cost control, merge checks,
  dataset selection and statistics (`tests/test_*.py`).
- **Integration tests:**
  - every system runs end to end on a scripted bug with a fake model (`tests/test_systems.py`, `tests/test_pipeline.py`);
  - the demo server is started and called over HTTP, and the official-check flow runs against a stand-in harness
    (`tests/test_demo.py`);
  - replaying a recorded run through the real framework reproduces the same events, tokens and patch
    (`tests/test_demo.py`);
  - a real SWE-bench Docker container is started and used (`tests/test_docker_integration.py`, opt-in with
    `MABENCH_DOCKER=docker`).

## Repository layout

| Path | Purpose |
|---|---|
| `mabench/systems.py`, `config.py` | LangGraph systems and their feature flags |
| `mabench/agent.py`, `tools.py`, `sandbox.py` | Shared agent loop, tools, Docker sandbox |
| `mabench/budget.py`, `llm.py` | Token ledger, dollar cap, Vertex AI client |
| `mabench/dataset.py`, `run.py`, `evaluate.py` | Issue selection, runner (with `--shard`), official scoring |
| `mabench/diagnose.py`, `analysis.py` | Mechanism metrics, failure labels, statistics, figures |
| `mabench/merge.py`, `progress.py`, `provenance.py` | Merging machines' results, progress, commit/prompt records |
| `mabench/demo.py`, `demo.html`, `replay.py` | Side-by-side replay and live viewer; `demo/` holds its bundled runs |
| `notebooks/results_analysis.ipynb` | Analysis notebook: every table and number in the report |
| `paper/` | Final report (LaTeX source, figures, PDF) |
| `scripts/run_phase.sh` | Runs one test-split phase on given shards |
| `reports/diagnose*/` | Development-split diagnosis summaries |
| `docs/` | Experiment log, diagnosis, analysis plan, run plan, cloud setup, related work |

## Troubleshooting

| Problem | Fix |
|---|---|
| `paid calls are locked` | Intended. Set `MABENCH_CREDIT_CONFIRMED=1` only once the credit is confirmed |
| `refusing project` | Set `MABENCH_PROJECT` to the one GCP project that paid runs may bill |
| `paid runs need a clean git checkout` / `not on the frozen code` | Run `git checkout v3-frozen` and make sure `git status --short` prints nothing |
| `gcloud` reauthentication error | On the VM, use the service account (`docs/gcp_setup.md` step 7); on a laptop, `gcloud auth login` |
| Vertex HTTP 404 | The model is not available in that project or location; use location `global` |
| Vertex HTTP 429 | Rate limit; rerun the same command to retry the failed runs, or lower `--workers` |
| `KeyError: 'image'` when scoring | Score against `SWE-bench/SWE-bench_Verified` (already the default at `v3-frozen`) |
| Docker commands fail on Windows | Use `--exec` in the WSL command so quoting is preserved |
| Disk fills up | Images are about 2.9 GB each; run `docker image prune -a` between batches |
| A run shows `error.json` | Read the error, then rerun the same command to retry it |
| `merge` refuses a folder | It mixes commits or prompt versions, has duplicates or is unscored; run `mabench.evaluate` on it first |
