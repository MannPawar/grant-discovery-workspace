# Evaluation

Four analyses of the running prototype, each a script in this folder that writes
its report and raw data to `results/`. All four use the app's own code paths,
unmodified.

| Analysis | Question it answers | Script | Report |
|---|---|---|---|
| Weight sensitivity | Do rankings depend on the exact fit-scoring weights? | `weight_sensitivity.py` | `results/weight_sensitivity.md` |
| Allowable weight ranges | How far can each weight move before the recommendations change? | `weight_ranges.py` | `results/weight_ranges.md` |
| Discovery accuracy | Are discovered grants real, live, current and correctly extracted? | `accuracy_audit.py` | `results/accuracy_audit.md` |
| Timed workflow | How long does the system's part of the workflow take? | `timed_workflow.py` | `results/timed_workflow.md` |

The sample the sensitivity analyses and the audit read is
`results/grant_sample.json`: 62 grants extracted live across three funding goals
on 11 November 2026 with `qwen3:4b` running locally through Ollama, collected by
`collect_grants.py`.

## Headline results

**Weights.** Under 2,000 random perturbations of up to ~20% per weight, 91% of
the top five recommendations are retained (mean Kendall's τ = 0.88). Arbitrary
weightings change the top recommendation about half the time, so the weights
carry information without the ranking being fragile to their exact values.

**Allowable ranges.** Moving one weight at a time, with the others fixed and the
3 expired grants excluded (59 grants), each weight can vary widely before the top
five changes in any of the three searches. Goal alignment, for example, can take
any value from 0.07 to 0.38 instead of 0.26. This is the result the paper reports.

**Accuracy.** Of 38 unique grants checked against their live source pages, every
title appeared on its source, and every extracted deadline (5/5) and award amount
(9/9) matched the grant's own page. Coverage is the limitation: deadlines were
extracted for 11 of 38 grants and amounts for 9, because extraction returns
nothing rather than guess.

**Time.** One end-to-end run on an 8 GB laptop GPU took 13 min 49 s for discovery
across 11 sources and 3 min 31 s to draft 11 sections, 17 min 19 s of unattended
system time. 97% of discovery time is model inference.

## Reproducing

From the repository root, with the environment from the main README:

```bash
python evaluation/weight_sensitivity.py      # seconds; no model calls
python evaluation/weight_ranges.py           # seconds; no model calls
python evaluation/accuracy_audit.py          # about a minute; fetches live pages
python evaluation/timed_workflow.py          # ~20 min on a local 4B model
python evaluation/collect_grants.py          # rebuilds the sample; ~30 min locally
```

The sensitivity analysis uses a fixed seed and regenerates exactly from the saved
sample. The audit and the timing depend on live web pages and on the model, so a
re-run will differ in detail.

To test a different set of weights, and see how far it moves the ranking from the
published ones:

```bash
python evaluation/weight_sensitivity.py --weights deadline_quality=0.14,location_alignment=0.04
```

## Method notes

- **No model judges another model.** Every audit check is verified against the
  source page itself.
- **Field checks use the grant's own page only.** A search-results page shows the
  user's query and every other grant's dates and amounts, so using it would let a
  deadline "verify" against a neighbouring row.
- **Standing listings were extracted once.** Pages that return the same content
  whatever the query were extracted for the first goal and reused for the other
  two.
- **Drafting was timed against a placeholder corpus.** Three short synthetic
  passages, built in memory and labelled as such. Retrieval is lexical, so corpus
  size has little effect on timing.
- **The published sample omits source page text.** The listing-page text captured
  at extraction was removed before publication; no analysis uses it.
