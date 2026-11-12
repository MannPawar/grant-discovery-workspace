# Grant Central Station (GCS)

A Streamlit application that helps an applicant find relevant grant opportunities and draft applications grounded in their own past submissions.

Nothing in the code assumes a particular kind of applicant. The scoring rubric, prompts, and source queries all read from a single configurable profile, so the same tool serves a nonprofit, a university principal investigator, a small business pursuing SBIR awards, or an individual applying for a fellowship. Switching between them is a config edit, not a code change.

It does two things:

1. **Discovery.** Fetches grant listing and search pages, uses an LLM to extract structured opportunity records from unstructured HTML, then scores each one against a configurable organization profile using a deterministic rubric.
2. **Drafting.** For a selected opportunity, discovers the application's question set, retrieves supporting evidence from your own PDF archive, and generates section-by-section narrative with page-level citations.

The LLM reads pages. It never assigns scores. All ranking is fixed arithmetic over an explicit rubric, so results are reproducible and every ranking can be explained.

## Configure it for your organization

Everything applicant-specific lives in one block: `ORG_PROFILE` in [grant_workspace/config.py](grant_workspace/config.py). It ships with neutral placeholder values. Replace them before running a real search, or the ranking will score generic language rather than language relevant to your work.

Two fields determine what kind of applicant the tool represents:

- `applicant_type` — how a funder would describe you ("nonprofit organization", "principal investigator", "small business", "individual artist"). It is injected into extraction and drafting prompts, and substituted into any source query containing `{a}`.
- `eligibility_terms` — the words signalling an opportunity is open to you. These drive the applicant-fit score directly. `config.py` lists ready-made sets for academic research, small business, individual, and government applicants.

The profile controls the ranking vocabulary, retrieval phrase bonuses, prompt framing, and interface text. Nothing downstream hardcodes a domain.

## Sources

Grant sources are defined in the same file, in `GRANT_SOURCES`. Every entry was verified live: HTTP 200, enough anchors and text for the extraction agent's cheap path, and query responsiveness measured by fetching two unrelated queries and comparing the resulting links.

They fall into three kinds:

- **Query-responsive (5).** Results genuinely change with your funding goal: Simpler.Grants.gov, a general web search, Terra Viva Grants, Proposals for NGOs, Skoll.
- **Standing listings (6).** Pages of current opportunities that return the same content whatever you search for, so they are scanned each run but not filtered by your goal: Philanthropy News Digest RFPs, The Grant Portal, GrantWatch, Instrumentl, Kresge, Gates. Deduplication absorbs the repeat hits.
- **Reference only (1).** LinkedIn, which is never fetched; use the sidebar import tool.

Sources go dark without warning. Several well-known ones already have and were removed rather than left in place returning nothing: GlobalGiving and UN Women now serve 403 to automated requests, the Ford Foundation grants database 404s, and DuckDuckGo's HTML endpoint returns a bot-challenge page to every query. If yields drop, re-check the general web search first, since search engines block scrapers most aggressively.

## Country filter

`Global / International` is the no-filter option: it never excludes anything, though grants that describe global or international reach still score slightly higher. Selecting specific countries turns filtering on, dropping grants that mention none of them. Selecting both keeps filtering off while still rewarding the specific matches.

Countries are passed to the extraction agent as relevance hints. They do not change which pages get fetched.

Country matching is exact on the country name, so a grant that says "Kenyan schools" without ever writing "Kenya" will not match. If that costs you results, add the demonym as a second selection or keep `Global / International` selected so nothing is dropped.

## How stored grants are reused

Every result is written to the shared store. On each search, grants found by earlier runs are pulled back, **re-ranked from scratch against the current funding goal and country filter**, and merged into the results. A grant's persisted score was computed against whatever goal was current when it was discovered, so reusing it would rank it against the wrong question.

A live result always beats a stored copy of the same grant: the fetch that just happened has the current deadline and status. Merged results are badged **"From earlier run"** so nobody reads an old deadline as freshly confirmed.

Stored grants that have visibly closed are dropped before merging, controlled by two settings in `config.py`:

- `DROP_EXPIRED_STORED_GRANTS` drops anything whose status says closed or whose deadline has demonstrably passed. Deadlines are free text, so parsing is best effort and biased toward keeping: anything unparseable counts as unknown, never as expired, and rolling or ongoing deadlines never expire.
- `MAX_STORED_GRANT_AGE_DAYS` (default 365) drops grants first recorded longer ago than this, whatever the deadline says. This is the backstop for grants whose deadline never parsed ("Unknown", "See post"), which deadline checking alone can never retire. Set to 0 to disable.

Whatever gets dropped is reported in the per-run search audit, so a shrinking result count is explainable rather than mysterious.

Grants found live are checked too, controlled by `DROP_EXPIRED_LIVE_GRANTS`. Some sources keep old calls online indefinitely: an audit of live results found 3 of 5 extracted dated deadlines had already passed, one from 2019. A live grant is hidden only when its own listing shows a passed deadline or a closed status; the count appears in the search audit under "Expired listings". Rolling and unparseable deadlines are never treated as passed, and an ambiguous date such as `06/10/2026` (June or October, depending on the source's country) only counts as passed if both readings are in the past.

## Run locally

Requires **Python 3.13 or newer**. Verified on 3.13.5 and 3.14.3.

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Copy `.streamlit/secrets.toml.example` to `.streamlit/secrets.toml` and fill in your Supabase project URL and anon key. Then run the schema in [schema.sql](schema.sql) once in the Supabase SQL editor.

```bash
streamlit run app.py
```

Pick an LLM provider in the sidebar. Options are Ollama running locally, OpenAI, Google Gemini, Anthropic, and OpenRouter. Nothing works without a reachable model, since every source is read by the agent; the app warns you up front if the current settings cannot reach one.

## Add your document corpus

Drop PDFs into:

- `corpus/applications/` — past grant applications. Weighted higher in retrieval, because language that has already been through a funder's process beats language written for marketing.
- `corpus/supporting/` — impact reports, decks, evaluations, and other supporting material.

Both directories are gitignored. You can also upload documents at runtime through the sidebar, which is the better option for a hosted deployment.

## Deploy

Deploys to Streamlit Community Cloud from a GitHub repo. Add `SUPABASE_URL` and `SUPABASE_KEY` under the app's Advanced settings. Do not commit `secrets.toml`.

## Layout

```
app.py                          Streamlit UI, caching, session state
grant_workspace/
  config.py                     Organization profile, sources, tuning constants
  models.py                     Dataclasses for opportunities, chunks, drafts
  search.py                     Fetch, clean, LLM extraction, ranking
  corpus.py                     PDF ingestion, chunking, lexical retrieval
  drafting.py                   Question discovery, generation, citations
  llm.py                        Provider-agnostic LLM dispatch
  cloud_store.py                Supabase persistence over PostgREST
  vector_store.py               Compatibility alias for cloud_store
  linkedin_pipeline.py          Import grant posts pasted from LinkedIn
tests/                          Unit tests for ranking and drafting
corpus/                         Your PDFs (gitignored)
```

## Notes

- Retrieval over your document corpus is lexical, using token overlap with phrase and provenance bonuses. It does not use embeddings.
- Some sources rate-limit or block automated requests. The app records what each source returned in a per-run audit panel rather than failing.
- Extraction prompts instruct the model to return null rather than guess. Deadlines and funding amounts are never invented, and low-confidence extractions are discarded.

## Tests

```bash
python -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE).
