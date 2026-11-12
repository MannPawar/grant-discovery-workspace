# Discovery accuracy audit

38 unique grants from `grant_sample.json` (model `qwen3:4b`, collected 2026-11-12T01:35:03+00:00), audited against their live source pages on 2026-11-11. No language model is used in any check.

| Check | Result |
|---|---|
| Link loads | 38/38 (100%) |
| Link blocked to automated access | 0/38 (0%) |
| Page type: opportunity | 23/38 (61%) |
| Page type: secondary write-up | 8/38 (21%) |
| Page type: category page | 7/38 (18%) |
| Title grounded in source (≥70% of its words on the page) | 38/38 (100%) |
| Title not found in source | 0/38 (0%) |
| Deadline extracted | 11/38 |
| Extracted deadline is rolling / ongoing | 6/11 (55%) |
| Extracted dated deadline appears on the grant's page | 5/5 (100%) |
| Extracted deadline already passed | 3 of 11 extracted |
| Award amount extracted | 9/38 |
| Extracted amount appears on the page | 9/9 (100%) |
| Summary contains goal words the source never uses | 2/38 |

## By source

| Source | Grants | Live | Title grounded | Deadline | Amount |
|---|---|---|---|---|---|
| Terra Viva Grants | 12 | 12 | 12 | 4 | 3 |
| Proposals for NGOs | 8 | 8 | 8 | 0 | 0 |
| The Grant Portal | 6 | 6 | 6 | 6 | 2 |
| Simpler.Grants.gov | 6 | 6 | 6 | 1 | 4 |
| Instrumentl | 5 | 5 | 5 | 0 | 0 |
| Gates Foundation | 1 | 1 | 1 | 0 | 0 |

## Summaries that echo the goal

Goal words in the model-written summary that never appear in the source.

- **United Nations Educational, Scientific, and Cultural Organization — Yo** (Terra Viva Grants): education
- **Telehealth Nutrition Services Network Grant Program** (Simpler.Grants.gov): rural

## Individual failures

| Grant | Source | Problem |
|---|---|---|
| Johns Hopkins Demographics and Planetary Health Story Prize | Terra Viva Grants | deadline '09 October 2026' passed |
| Reckitt Lead2030 Challenge for SDG 6 (Clean Water and Sanita | Terra Viva Grants | deadline '10 March 2024' passed |
| ENGIE Africa Corporate Foundation Urban Power & Clean Water  | Terra Viva Grants | deadline '06 June 2019' passed |
