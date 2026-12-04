# Related Work Notes

> Status: notes from a search on 2026-12-02, based on abstracts and search summaries. **Check every number against
> the original paper before it goes into the report or slides.**

## 1. Single agent vs multi-agent at equal compute

| Work | Setting | Finding | Relation to us |
|---|---|---|---|
| Tran & Kiela, "Single-Agent LLMs Outperform Multi-Agent Systems on Multi-Hop Reasoning Under Equal Thinking Token Budgets" ([alphaXiv 2604.02460](https://www.alphaxiv.org/abs/2604.02460)) | Multi-hop reasoning; Qwen3, DeepSeek-R1-Distill, Gemini 2.5 | With thinking tokens normalized, single agents match or beat multi-agent setups; reported multi-agent gains are largely unaccounted compute | Same motivation as our proposal, but reasoning, not coding |
| "At Equal Inference Cost, Multi-Agent Structure Does Not Beat a Single Frozen Agent" ([arXiv 2609.04217](https://arxiv.org/abs/2609.04217)) | WebShop, ALFWorld; fixed number of model calls | Teams only match one agent even with 2–3× compute; at equal cost structure adds cost without clear benefit | Same question, non-coding tasks |
| Kim et al., "Towards a Science of Scaling Agent Systems" ([arXiv 2512.08296](https://arxiv.org/abs/2512.08296)) | Several benchmarks incl. **SWE-bench Verified** (20-instance subset), 8 models × 5 architectures, budget-matched | All multi-agent architectures slightly worse on SWE-bench Verified (about −2% to −15%); tool-heavy tasks suffer most from coordination overhead | Closest work. Compares generic architectures on a small subset; does not diagnose *why* role-based teams fail or fix it |
| PACE, "More Agents, More Samples, or More Thinking?" ([arXiv 2611.17610](https://arxiv.org/pdf/2611.17610)) | Meta-analysis | Budget-matched comparisons are rare; in aggregate multi-agent systems are slightly behind sampled baselines | Supports the value of our equal-budget design |
| "Multi-Agent Reasoning Improves Compute Efficiency" ([arXiv 2605.01566](https://arxiv.org/pdf/2605.01566)) | Reasoning, Pareto-optimal scaling | Opposite view: well-designed multi-agent pipelines can be more compute-efficient | Counterpoint to mention |
| EvoMAS ([arXiv 2602.06511](https://arxiv.org/pdf/2602.06511)) | SWE-bench, evolved multi-agent systems | Beats a looped single SWE-agent at about equal tokens (~31M) | Counterpoint; much larger budgets and an evolved, not fixed, team |
| "Phase Transition for Budgeted Multi-Agent Synergy" ([arXiv 2601.17311](https://arxiv.org/pdf/2601.17311)) | Theory | Frames scale-up (stronger single agent) vs scale-out (more agents) under a fixed budget | Framing |

## 2. Why multi-agent systems fail

| Work | Finding | Relation to us |
|---|---|---|
| Cemri et al., "Why Do Multi-Agent LLM Systems Fail?" (MAST, [arXiv 2503.13657](https://arxiv.org/abs/2503.13657)) | 14 failure modes in 3 categories (specification, inter-agent misalignment, task verification) from 1600+ annotated traces of 7 frameworks; failures stem mostly from organizational design and coordination, not individual agents | Our failures map onto it: the Architect never handing off and the Coder not acting on the handoff are coordination failures; B targets task verification. Their labels are human-annotated; ours are rule-based on objective evidence plus a spot-check |

## 3b. Why a Tester that checks its own team's patch has a ceiling (relevant to B)

From a search on 2026-12-04, based on abstracts and search summaries; check before citing.

| Work | Finding | Relation to us |
|---|---|---|
| Wang, Pradel & Liu, "Are 'Solved Issues' in SWE-bench Really Solved Correctly?" ([arXiv 2503.15223](https://arxiv.org/abs/2503.15223), ICSE 2026) | Patches that pass the available tests can still be wrong: 7.8% of "correct" patches fail the developers' full test suite; about 29.6% of plausible patches behave differently from the reference; resolution rates are inflated by about 6.2 points | The same gap in reverse: our Tester sees only the repository's existing tests, which a wrong fix often passes |
| SWE-Bench+ ([arXiv 2410.06992](https://arxiv.org/abs/2410.06992)) | Many suspicious fixes come from weak tests or solution leakage | Weak tests also limit what our Tester can check |
| Self-verification of generated code ([arXiv 2405.12641](https://arxiv.org/abs/2405.12641)) | ChatGPT often judges its own incorrect code as correct; a test-report prompt barely helps for code generation | Matches our false passes: the same model fixes and verifies |
| Stechly et al., self-verification in reasoning and planning ([arXiv 2402.08115](https://arxiv.org/abs/2402.08115), ICLR 2025) | Self-critique does not reliably catch errors and can hurt by rejecting valid answers | General reference for self-verification limits |
| VerifierBench ([arXiv 2610.28679](https://arxiv.org/abs/2610.28679)) | "Confirmatory self-testing": agent-written tests check that the chosen solution is accepted, not that it meets the task | Our Tester's reproduction scripts share the Coder's understanding of the bug |
| SWT-Bench ([arXiv 2406.12952](https://arxiv.org/abs/2406.12952)); TDD-Bench Verified; Agentless | Writing a reproduction test from the issue (fails before the fix, passes after) is its own hard task; Agentless generates such tests and uses them to rank candidate patches | The future-work direction for B: write the test from the issue before seeing the patch |

## 3. Budget awareness

| Work | Finding | Relation to us |
|---|---|---|
| BAGEN ([arXiv 2606.00198](https://arxiv.org/pdf/2606.00198)) | Tests whether agents can estimate their remaining spend; includes SWE-bench | We give every system the same remaining-budget line, so awareness is not a team-only advantage |
| "Does Your Agent Need to Know Its Budget?" ([arXiv 2611.21614](https://arxiv.org/pdf/2611.21614)) | Placebo-controlled study of budget information for coding agents | Relevant to our fairness setting; read before writing the method section |
| "Budget-Aware Tool Use Enables Effective Agent Scaling" ([arXiv 2511.17006](https://arxiv.org/pdf/2511.17006)) | A budget tracker improves SWE-bench Verified resolve rate at similar cost | Same idea at the single-agent level |

## 4. How we position the project

- **Not new:** "at equal budget a multi-agent team does not beat one agent". Our dev result (single 3/14, baseline 3/14)
  is consistent with Kim et al. and Tran & Kiela; we present it as agreement, not discovery.
- **Our contribution:**
  1. A role-based coding team (Architect → Coder → Tester) on real SWE-bench Django issues, split into single-file and
     multi-file, with every call and handoff charged to one budget.
  2. A rule-based diagnosis of *where* the team loses: the Architect never hands off (10 of 11 baseline failures);
     after that is fixed, the Coder does not act on the handoff.
  3. Evidence that a prompt instruction does not change this behavior but **framework enforcement** does
     (handoff: Coder reached 4/14 → 14/14, resolved 3/14 → 8/14 on dev).
  4. Per-role budget enforcement; we did not find prior work that enforces token shares per role.
- **Slide line:** prior work shows multi-agent teams do not win at equal budget, but not why or how to fix it; we
  diagnose why for coding teams and test framework-level fixes.

## 5. To do before citing

- Read Kim et al. (method and SWE-bench section), Tran & Kiela, and MAST in full; confirm numbers and venues.
- Check whether any of these use role-based coding teams with per-role budgets (our search found none).
