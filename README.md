# Diagnosing and Improving Multi-Agent Coding Teams Under a Fixed Token Budget

COMSE6998-007, Fall 2026. Zhenjie Zhu, Haotian Lei, Luke Liang.

Do multi-agent coding teams beat one strong agent when both get the **same token budget**? This repository compares three LangGraph systems on Django bugs from SWE-bench Verified:

| System | Design |
|---|---|
| `single` | One agent with a terminal loop and context compaction |
| `baseline` | Architect, Coder, and Tester with free-form handoffs |
| `improved` | The team with budget-aware handoff plus (A+) a persistent case file with code excerpts and (B) verified tests with escalation back to the Architect |
| `simple` | The team plus the proposal's simple candidates: structured handoffs, a shared work record, and a fix-loop limit |
| `handoff` | The team with budget-aware handoff: each role turn gets an enforced share of the remaining budget (Architect 35%, Coder 35%, Tester 30%; unused tokens flow forward), is asked once to finish when it is used up, and is then handed off by the framework |

The case-file group (A, A+, edit checkpoint) and B can each be switched off for ablations (`improved-no-A`, `improved-no-B`); both ablations keep the handoff, and `handoff` alone is the third ablation.

- **A, case file:** the framework keeps the Architect's root cause, the files inspected, and every fix attempt with its test output, and shows this record to every agent. Only the Architect can change the root cause.
- **A+, code anchors:** the Architect also names up to three code locations (file and line range). The framework copies those lines, as they currently are in the repository, into every later agent's task, so the Coder can edit without re-reading them. If the Architect is handed off by force, its last source reads become the anchors.
- **Edit checkpoint:** a Coder turn that has used 40% of its share without changing any source file is told to make its best edit now, and until its first source edit the framework refuses `search`, `run_command` and reads of files outside the anchored files and the files it already read.
- **B, evidence-based acceptance and escalation:** the Tester's `passed=true` counts only if its last run of the relevant tests or of a reproduction script under `.mabench_scratch/` exited 0; a Tester turn that has used 60% of its share may then only run tests or existing scratch scripts and call `finish` (verdict lock), so it ends with a verdict instead of a forced handoff; a round with an empty patch skips the Tester; after two failed rounds the team returns to the Architect for one re-diagnosis instead of looping.

Fairness settings shared by every system: the Django test-runner hint, a scratch directory excluded from patches, write limits for the Architect and Tester, and the same remaining-budget line on every call. All systems share the model, sampling settings, tools, step limit, and token budget. The budget counts every prompt, handoff, and retry.

> **Status:** the harness is built and tested offline. No experiment has been run, so this repository contains no results yet.

## Research questions

1. Where does a typical multi-agent team lose performance and budget?
2. Which targeted changes reduce those losses, and by how much?
3. Under the same budget, how do the single agent, baseline team, and improved team compare in resolved rate, cost, and latency?

## Repository layout

| Path | Purpose |
|---|---|
| `mabench/systems.py` | The LangGraph systems |
| `mabench/agent.py`, `tools.py`, `sandbox.py` | Shared agent loop, tools, and Docker sandbox |
| `mabench/budget.py`, `llm.py` | Token ledger, dollar cap, and Vertex AI client |
| `mabench/dataset.py` | Disjoint development and test issue selection |
| `mabench/run.py`, `evaluate.py` | Experiment runner and official SWE-bench scoring |
| `mabench/diagnose.py`, `analysis.py` | Waste metrics, statistics, and figures |
| `mabench/demo.py` | Side-by-side live and replay viewer |

## Installation

Requires Python 3.10+, Git, and x86-64 Docker. On Windows, use Docker inside WSL2.

**On Google Cloud (what we use for paid runs):** follow [docs/gcp_setup.md](docs/gcp_setup.md), a step-by-step guide from redeeming the course credit to running one shard of the experiments.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
pytest
```

To include the real-container test (downloads a 2.9 GB image, makes no LLM calls):

```powershell
$env:MABENCH_DOCKER = "wsl -d Ubuntu-20.04 --exec docker"
pytest tests/test_docker_integration.py
```

## Try the demo at no cost

```bash
python -m mabench.demo
```

Open <http://127.0.0.1:8765>. The viewer needs only the Python standard library and works offline.

- **Replay:** picks one of five showcase bugs from the test split (`demo/showcase.json`) and replays the recorded
  runs of the single agent, the baseline team and the improved team side by side on a shared token clock: role
  budgets, forced handoffs, edits, test runs, the final patch and the official SWE-bench verdict. Every number on
  the page is read from the trace, result and verdict files in `demo/runs`; nothing is hard-coded.
- **Run live:** runs the real framework again now on a harder bug (django-11532, gold fix in 5 files) inside its
  official Docker image, one thread per system. Every search, edit and test command runs now; only the model is
  replaced by the replies it gave in the recorded run (`mabench/replay.py`), so there are no model calls and no cost.
  The replay reproduces the recorded runs event for event (same token counts, handoffs and patch). It needs
  `pip install -e ".[eval]"`, Docker and the issue's image; `--live-sample` uses a tiny scripted bug instead.
- **Check this patch with the official tests now:** runs the official SWE-bench harness on a recorded patch and shows
  its steps and result (tests for the bug that now pass, existing tests that still pass). It needs
  `pip install -e ".[eval]"`, Docker and the issue's image; for django-11532 it takes about 30 seconds on an M-series
  Mac and reproduces the recorded verdict.
- `python -m mabench.demo results/final` shows every run of the merged experiment instead of the bundle, and
  `python -m mabench.demo --export results/final` rebuilds `demo/runs` from it.
- Keys: <kbd>Space</kbd> play or pause, <kbd>R</kbd> replay, <kbd>E</kbd> jump to the result. The 4-minute demo
  script is in `docs/demo_script.md`.

## Dataset

```powershell
New-Item -ItemType Directory -Force data
Invoke-WebRequest -Uri "https://huggingface.co/api/datasets/princeton-nlp/SWE-bench_Verified/parquet/default/test/0.parquet" -OutFile data/swebench_verified.parquet
python -m mabench.dataset
```

SWE-bench Verified has 231 Django issues: 199 single-file and 32 multi-file. The manifest takes 7 development and 25 test issues per category, chosen by a hash of the issue ID. All design decisions must use `dev` only.

## Running experiments

**Paid runs are locked.** A run needs `--paid`, a dollar cap, token prices, `MABENCH_CREDIT_CONFIRMED=1`, `MABENCH_PROJECT=<gcp project id>`, and a clean git checkout (every result records its commit and prompt version). Without `--paid`, the command only prints the run count and worst-case cost.

```powershell
# 1. Preview
python -m mabench.run --split dev --per-category 3 --budgets 50000 100000 200000 --exp results/pilot --usd-in <IN> --usd-out <OUT>

# 2. Pilot, only after the credit is confirmed
$env:MABENCH_CREDIT_CONFIRMED = "1"
python -m mabench.run --split dev --per-category 3 --budgets 50000 100000 200000 --exp results/pilot `
  --model <MODEL> --usd-in <IN> --usd-out <OUT> --usd-cap 10 --paid --docker "wsl -d Ubuntu-20.04 --exec docker"

# 3. Diagnose the baseline
python -m mabench.diagnose results/pilot

# 4. Final experiment: each person runs their shards and phases (docs/test_runs.md), e.g.
bash scripts/run_phase.sh 1 "1 2 3 7" 90      # runs, scores with the official harness, prints progress
python -m mabench.progress results/final      # finished / failed / resolved per system and budget, spend

# 5. Merge the folders from all machines (refuses mixed commits or prompt versions)
python -m mabench.merge results/final_a results/final_b results/final_c --out results/final

# 6. Diagnosis, pre-registered tests (docs/analysis_plan.md), tables and figures
python -m mabench.diagnose results/final
python -m mabench.analysis results/final
```

Rerunning a command skips finished issues and retries failed ones. Spending is logged per LLM call in `spend.jsonl`, so the cap holds across restarts.

## Statistics

Resolved rates are compared on the same issues with exact McNemar tests, token use with Wilcoxon signed-rank tests, and p-values are Holm-corrected.

## Troubleshooting

| Problem | Fix |
|---|---|
| `paid calls are locked` | Intended until the credit is confirmed |
| `refusing project` | Set `MABENCH_PROJECT` to the one GCP project paid runs may bill |
| `gcloud` reauthentication error | `$env:CLOUDSDK_ACTIVE_CONFIG_NAME="genai-final"; gcloud auth login` |
| Vertex HTTP 404 | The model is unavailable in that project or location |
| Docker commands fail on Windows | Use `--exec` in the WSL command so quoting is preserved |
| Disk fills up | Images are about 2.9 GB each. Run `docker image prune -a` between batches |
| A run shows `error.json` | Read the error, then rerun the same command to retry it |
