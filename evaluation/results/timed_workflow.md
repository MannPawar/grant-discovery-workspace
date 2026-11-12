# Timed workflow

Measured 2026-11-12T02:15:34+00:00 on `qwen3:4b` via Ollama (Local) (Windows-11-10.0.26200-SP0). Goal: "community health clinics in rural areas". One end-to-end run.

## System time

| Stage | Time | Model calls | Of which model time |
|---|---|---|---|
| Discovery: search 11 sources, extract, rank | 13:49 | 16 | 13:22 |
| Drafting: discover questions, write 11 sections | 3:31 | 12 | 3:29 |
| **Total system time** | **17:19** | | |

Discovery returned 15 ranked grants. Model inference accounts for 97% of discovery time; fetching, cleaning and ranking account for the rest.

Drafting ran for "Conservation, Food and Health Foundation — Local Project Support" against a placeholder corpus (timing only).

## Per source

| Source | Grants | Time | Model calls |
|---|---|---|---|
| Simpler.Grants.gov | 6 | 126.5s | 1 |
| Web Search | 0 | 115.6s | 2 |
| Terra Viva Grants | 1 | 110.2s | 1 |
| Proposals for NGOs | 0 | 52.5s | 2 |
| Skoll Foundation | 0 | 84.5s | 2 |
| Philanthropy News Digest RFPs | 0 | 28.8s | 2 |
| The Grant Portal | 6 | 124.3s | 1 |
| GrantWatch | 0 | 0.3s | 0 |
| Instrumentl | 0 | 100.8s | 2 |
| Kresge Foundation | 0 | 36.4s | 2 |
| Gates Foundation | 2 | 48.4s | 1 |

## Who does what

| Step | Done by | Timed here |
|---|---|---|
| Enter funding goal, optional country filter | Person | No |
| Search sources, extract grants, score and rank | System | Yes |
| Review ranked shortlist, choose a grant | Person | No |
| Discover application questions, draft each section with citations | System | Yes |
| Review and edit draft, check cited sources | Person | No |
| Submit to funder | Person | No |

Drafting detail: question discovery 85s, then 11 sections at about 11.3s each. Derived from the call log: one question-discovery call plus one call per section. The original run's script read the wrong attribute and printed 0.

The first model call of the run includes loading the model onto the GPU, as a first search of the day would.
