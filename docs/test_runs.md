# Test-split runs: who runs what

The final experiment runs on the 50 test issues (25 single-file, 25 multi-file) with the frozen code at the git tag
`v3-frozen`. Three people run disjoint shards at the same time, each on their own VM (`docs/gcp_setup.md`) and their
own credit. Haotian merges the results. What gets tested and how is fixed in advance in `docs/analysis_plan.md`.

## What runs, in order

| Phase | Systems | Budget | Issues | Answers | Estimate (all 3 people) |
|---|---|---|---|---|---|
| 1 | single, baseline, improved | 400k | all 50 | RQ3 main table | ~$83 |
| 2 | improved-no-A, improved-no-B | 400k | 25 multi-file | RQ2 ablations | ~$30 |
| 3 | single, baseline, improved | 800k | 25 multi-file | RQ3 budget curve, hypothesis on multi-file | ~$71 |
| 4 | single, baseline, improved | 800k | 25 single-file | RQ3 budget curve on single-file | ~$71, only partly affordable |

Phases 1–3 (~$184) fit in the ~$235 of credit; phase 4 runs until each person's cap and the report gives how many
issues it covers. The order puts what the proposal promises first: the main comparison, then one-at-a-time
ablations, then the larger budget on multi-file bugs, where the proposal expects teams to become competitive.

Per-run cost measured on dev: about $0.55 at 400k and $0.95 at 800k, so one issue costs about $1.65 (phase 1),
$1.20 (phase 2) and $2.85 (phases 3 and 4). A run takes about 5 minutes at 400k with 4 in parallel.

## Shards and assignment

`--shard K/10` splits the issues into 10 disjoint parts, round-robin within each category: shards 1–5 have 6 issues
(3 single, 3 multi), shards 6–10 have 4 (2 single, 2 multi).

| Person | Credit | Cap | Phases 1, 3, 4 shards | Phase 2 shards | Expected spend |
|---|---|---|---|---|---|
| Zhenjie | ~$100 | **90** | 1 2 3 7 (22 issues) | 1 2 3 7 | 1: $36 → 2: $49 → 3: $81 → 4 until $90 |
| Luke | ~$100 | **90** | 4 5 6 8 (20 issues) | 4 5 6 8 9 10 | 1: $33 → 2: $50 → 3: $79 → 4 until $90 |
| Haotian | ~$35 | **30** | 9 10 (8 issues) | none (Luke runs them) | 1: $13 → 3: $25 → 4 until $30 |

- The cap is a total for your `results/final` across all phases. Use the same cap in every phase.
- The cap leaves about $10 (Haotian $5) of credit for the VM and its disk, about $0.30 an hour while it runs plus about
  $0.80 a day for the disk. If your credit is lower than in the table, lower your cap so that it stays $10 below it.
- While runs are in flight the runner holds back their worst-case cost, so it stops starting new runs a few dollars
  before the cap. That is expected.

## Before you start

1. Your VM passes steps 8a–8d of `docs/gcp_setup.md`.
2. Check your remaining credit in the Billing page of your project and set the cap as above.
3. Update to the frozen code. The runner refuses any other commit:

   ```bash
   git fetch --tags && git checkout v3-frozen && git status --short
   ```

   `git status --short` must print nothing. Do not edit any file in the repository and do not `git pull` while you
   run: every result records its commit, and the merge refuses results from a different commit.

## Running

Start tmux (`tmux new -s run`, or `tmux attach -t run` if it exists), then run each phase with your own shards and
cap. Each command runs the phase, scores it with the official harness, and prints a progress table.

**Zhenjie**

```bash
bash scripts/run_phase.sh 1 "1 2 3 7" 90 && bash scripts/run_phase.sh 2 "1 2 3 7" 90 && bash scripts/run_phase.sh 3 "1 2 3 7" 90 && bash scripts/run_phase.sh 4 "1 2 3 7" 90
```

**Luke**

```bash
bash scripts/run_phase.sh 1 "4 5 6 8" 90 && bash scripts/run_phase.sh 2 "4 5 6 8 9 10" 90 && bash scripts/run_phase.sh 3 "4 5 6 8" 90 && bash scripts/run_phase.sh 4 "4 5 6 8" 90
```

**Haotian**

```bash
bash scripts/run_phase.sh 1 "9 10" 30 && bash scripts/run_phase.sh 3 "9 10" 30 && bash scripts/run_phase.sh 4 "9 10" 30
```

Leave tmux with **Ctrl+b, then d**. Each line chains the phases, so it can run overnight.

- **If anything stops it** (VM restart, network, a crash): rerun the same line. Finished runs are skipped, failed
  runs (`error.json`) are retried, and the spending log keeps the cap across restarts.
- **Failed runs left at the end:** rerun the phase that has them once more. If one still fails, post its path.
- **Cap reached:** the run stops by itself. That is the planned end of your share, not an error.

## Checking progress

From your laptop, without logging in:

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap --command 'cd ~/LLMBasedGenAI_FinalProject && .venv/bin/python -m mabench.progress results/final; echo "containers: $(docker ps -q | wc -l)"'
```

It prints finished, failed and resolved runs per system and budget, and the total spend. Healthy: `finished` grows
and `containers` is about 4 while a phase runs.

## Reporting in the group chat

After phase 1, and again when you are done, post the progress table. After phase 1, also compare the spend it prints
with the cost shown in the Billing page for Vertex AI. If Billing is more than 15% higher, say so before phase 2 so
everyone can lower their cap.

## Returning results

Send results twice: after phase 1 (so the presentation has the main table early) and when you are done. From your
laptop, with your own name in place of `NAME`:

```bash
gcloud compute ssh mabench-vm --tunnel-through-iap --command 'cd ~/LLMBasedGenAI_FinalProject && tar czf ~/final_NAME.tgz -C results final && sha256sum ~/final_NAME.tgz'
```

```bash
gcloud compute scp mabench-vm:~/final_NAME.tgz . --tunnel-through-iap
```

Send the file and the printed sha256 to Haotian, then **stop the VM** (`docs/gcp_setup.md` step 10). The stopped
disk still costs about $0.80 a day, so delete the VM (step 10) once Haotian confirms the merge worked.

## Merging (Haotian)

Each archive unpacks into its own folder, then `mabench.merge` combines them. It refuses runs from a different
commit or prompt version, a run present in two folders, and folders that were not scored. It also lists runs that
finished after scoring:

```bash
for n in zhenjie luke haotian; do mkdir -p results/final_$n && tar xzf final_$n.tgz -C results/final_$n --strip-components=1; done
```

```bash
python -m mabench.merge results/final_zhenjie results/final_luke results/final_haotian --out results/final
```

```bash
python -m mabench.diagnose results/final && python -m mabench.analysis results/final
```

Record each archive's sha256, the merge output and the spend in `docs/experiment_log.md`.

## Schedule

| When | What |
|---|---|
| 12/3 | Everyone starts phase 1, then lets the chain continue |
| 12/4 morning | Phase 1 archives sent; first main table |
| 12/4 evening | All phases done or capped; final archives sent; VMs stopped |
| 12/5 | Merge, analysis, figures, case studies |
| 12/6 | Demo recording, slides, rehearsal |
| 12/7 | Presentation and demo |
