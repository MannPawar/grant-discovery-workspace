# Weight sensitivity

20 unique extracted grants across 1 funding goals, model `qwen3:4b`, collected 2026-11-12T01:10:38+00:00. Rankings compared within each goal, against the default weights. Geographic gate off (the app's default selection).

## How much each factor varies across the sample

A factor that barely varies cannot reorder grants, whatever its weight.

| Factor | Default weight | Mean | SD | Distinct values |
|---|---|---|---|---|
| goal_alignment | 0.26 | 3.38 | 2.13 | 4 |
| mission_alignment | 0.22 | 1.89 | 0.63 | 3 |
| applicant_fit | 0.14 | 6.85 | 2.23 | 3 |
| evidence_alignment | 0.12 | 4.79 | 0.46 | 3 |
| deadline_quality | 0.10 | 4.65 | 2.52 | 2 |
| funding_level | 0.08 | 5.28 | 0.86 | 3 |
| location_alignment | 0.08 | 5.0 | 0.0 | 1 |

## Ranking stability under alternative weights

Kendall's tau-b of 1.0 is an identical ordering. Top-k overlap is the share of the default top k that remains in the alternative top k.

| Scenario | Mean tau | Worst tau | Top-1 kept | Top-3 overlap | Top-5 overlap |
|---|---|---|---|---|---|
| goal_alignment halved | 0.77 | 0.77 | 100% | 100% | 100% |
| goal_alignment raised 50% | 0.88 | 0.88 | 100% | 100% | 100% |
| goal_alignment removed | 0.606 | 0.606 | 0% | 67% | 80% |
| mission_alignment halved | 0.945 | 0.945 | 100% | 100% | 100% |
| mission_alignment raised 50% | 0.967 | 0.967 | 100% | 67% | 100% |
| mission_alignment removed | 0.895 | 0.895 | 100% | 100% | 80% |
| applicant_fit halved | 0.88 | 0.88 | 100% | 67% | 100% |
| applicant_fit raised 50% | 0.847 | 0.847 | 100% | 100% | 100% |
| applicant_fit removed | 0.625 | 0.625 | 100% | 33% | 80% |
| evidence_alignment halved | 1.0 | 1.0 | 100% | 100% | 100% |
| evidence_alignment raised 50% | 0.989 | 0.989 | 100% | 67% | 100% |
| evidence_alignment removed | 0.978 | 0.978 | 100% | 100% | 80% |
| deadline_quality halved | 0.978 | 0.978 | 100% | 100% | 100% |
| deadline_quality raised 50% | 1.0 | 1.0 | 100% | 100% | 100% |
| deadline_quality removed | 0.833 | 0.833 | 100% | 67% | 80% |
| funding_level halved | 0.967 | 0.967 | 100% | 67% | 100% |
| funding_level raised 50% | 1.0 | 1.0 | 100% | 100% | 100% |
| funding_level removed | 0.948 | 0.948 | 100% | 33% | 80% |
| location_alignment halved | 1.0 | 1.0 | 100% | 100% | 100% |
| location_alignment raised 50% | 1.0 | 1.0 | 100% | 100% | 100% |
| location_alignment removed | 1.0 | 1.0 | 100% | 100% | 100% |
| equal weights | 0.803 | 0.803 | 0% | 100% | 100% |
| local perturbation (~±20%) | 0.902 | 0.432 | 99% | 82% | 96% |
| arbitrary weights | 0.723 | 0.29 | 38% | 69% | 82% |
