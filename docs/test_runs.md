# Test-split runs: who runs what

The main experiment runs `single`, `baseline` and `improved` at 400k and 800k tokens on the 50 test issues
(25 single-file, 25 multi-file) with the frozen code `v3-frozen`. Each person runs whole shards on their own VM
(setup: `docs/gcp_setup.md`), so every issue a person runs gets all three systems and the comparison stays paired.

## Cost and credit

Measured on dev at list price: about $0.55 per run at 400k and about $0.95 per run at 800k, so one issue costs about
$1.65 at 400k and $2.85 at 800k (three systems each).

| | Issues | Estimate |
|---|---|---|
| 400k, all three systems | 50 | ~$83 |
| 800k, all three systems | 50 | ~$143 |
| Total | | ~$225 |

Credit available: Zhenjie ~$100, Luke ~$100, Haotian ~$35, about $235 in all. That is about the whole estimate with
no margin, so the runs go in two phases: 400k first (the main result, always completed), then 800k on as many issues
as the remaining credit allows, decided from the measured phase-1 cost.

## Shards

`--shard K/10` splits the issues into 10 disjoint parts, round-robin within each category:
shards 1–5 have 6 issues (3 single, 3 multi), shards 6–10 have 4 issues (2 single, 2 multi).

## Phase 1: 400k (12/3)

| Person | Shards | Issues | Estimate | `--usd-cap` |
|---|---|---|---|---|
| Zhenjie | 1, 2, 3, 7 | 22 | ~$36 | 45 |
| Luke | 4, 5, 6, 8 | 20 | ~$33 | 45 |
| Haotian | 9, 10 | 8 | ~$13 | 20 |

Inside tmux on your VM, with your shard numbers in the loop:

```bash
for K in 1 2 3 7; do MABENCH_CREDIT_CONFIRMED=1 python -m mabench.run --split test --systems single baseline improved --budgets 400000 --shard $K/10 --exp results/final --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap 45 --paid --docker docker --workers 4; done; python -m mabench.evaluate results/final
```

When it finishes, post in the group chat: issues finished, errors, and spend (the progress command in
`docs/gcp_setup.md` prints all three). Haotian then updates the per-issue cost and posts the phase-2 assignment.

## Phase 2: 800k (12/3–12/4)

Default: everyone runs 800k on the same shards as in phase 1. The cap is a total for `results/final`, so it includes
phase 1. Expected totals: Zhenjie ~$99, Luke ~$90, Haotian ~$36, which is too close to the credit, so the caps stop
each run with a few dollars left and any shard that did not finish at 800k is reassigned (or left out) after phase 1
costs are known.

| Person | Shards | `--usd-cap` (total) |
|---|---|---|
| Zhenjie | 1, 2, 3, 7 | 95 |
| Luke | 4, 5, 6, 8 | 95 |
| Haotian | 10, then 9 | 32 |

```bash
for K in 1 2 3 7; do MABENCH_CREDIT_CONFIRMED=1 python -m mabench.run --split test --systems single baseline improved --budgets 800000 --shard $K/10 --exp results/final --model gemini-3.8-flash --usd-in 1.50 --usd-out 7.50 --usd-cached 0.15 --usd-cap 95 --paid --docker docker --workers 4; done; python -m mabench.evaluate results/final
```

If 800k does not finish on every issue, the 800k analysis uses only the issues where all three systems finished, and
the report says how many.

## Returning results

Pack, copy and send `results/final` with its sha256 as in `docs/gcp_setup.md` step 9, then stop the VM.
