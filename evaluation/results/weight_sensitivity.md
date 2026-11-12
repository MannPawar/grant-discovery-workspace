# Weight sensitivity

62 unique extracted grants across 3 funding goals, model `qwen3:4b`, collected 2026-11-12T01:35:03+00:00. Rankings compared within each goal, against the default weights. Geographic gate off (the app's default selection).

## How much each factor varies across the sample

A factor that barely varies cannot reorder grants, whatever its weight.

| Factor | Default weight | Mean | SD | Distinct values |
|---|---|---|---|---|
| goal_alignment | 0.26 | 2.46 | 2.18 | 4 |
| mission_alignment | 0.22 | 1.64 | 0.88 | 5 |
| applicant_fit | 0.14 | 6.6 | 2.33 | 3 |
| evidence_alignment | 0.12 | 4.61 | 0.64 | 4 |
| deadline_quality | 0.10 | 4.84 | 2.48 | 3 |
| funding_level | 0.08 | 5.62 | 1.27 | 4 |
| location_alignment | 0.08 | 5.0 | 0.0 | 1 |

## Ranking stability under alternative weights

Kendall's tau-b of 1.0 is an identical ordering. Top-k overlap is the share of the default top k that remains in the alternative top k.

| Scenario | Mean tau | Worst tau | Top-1 kept | Top-3 overlap | Top-5 overlap |
|---|---|---|---|---|---|
| goal_alignment halved | 0.839 | 0.77 | 100% | 78% | 87% |
| goal_alignment raised 50% | 0.838 | 0.731 | 67% | 89% | 93% |
| goal_alignment removed | 0.634 | 0.582 | 67% | 67% | 80% |
| mission_alignment halved | 0.919 | 0.851 | 67% | 100% | 93% |
| mission_alignment raised 50% | 0.946 | 0.9 | 100% | 78% | 100% |
| mission_alignment removed | 0.872 | 0.798 | 67% | 89% | 80% |
| applicant_fit halved | 0.845 | 0.761 | 67% | 78% | 93% |
| applicant_fit raised 50% | 0.894 | 0.847 | 100% | 89% | 87% |
| applicant_fit removed | 0.625 | 0.549 | 67% | 44% | 60% |
| evidence_alignment halved | 0.98 | 0.95 | 67% | 100% | 100% |
| evidence_alignment raised 50% | 0.977 | 0.96 | 100% | 78% | 100% |
| evidence_alignment removed | 0.93 | 0.846 | 67% | 100% | 87% |
| deadline_quality halved | 0.967 | 0.952 | 67% | 100% | 100% |
| deadline_quality raised 50% | 0.993 | 0.99 | 100% | 100% | 100% |
| deadline_quality removed | 0.843 | 0.833 | 67% | 89% | 73% |
| funding_level halved | 0.96 | 0.952 | 67% | 67% | 93% |
| funding_level raised 50% | 0.99 | 0.971 | 100% | 100% | 100% |
| funding_level removed | 0.925 | 0.912 | 67% | 44% | 80% |
| location_alignment halved | 1.0 | 1.0 | 100% | 100% | 100% |
| location_alignment raised 50% | 1.0 | 1.0 | 100% | 100% | 100% |
| location_alignment removed | 1.0 | 1.0 | 100% | 100% | 100% |
| equal weights | 0.863 | 0.803 | 67% | 78% | 87% |
| local perturbation (~±20%) | 0.881 | 0.432 | 81% | 80% | 91% |
| arbitrary weights | 0.717 | 0.29 | 49% | 64% | 76% |
