# Grant Central Station (GCS)

A prototype that finds grant opportunities for an applicant, ranks them with a
transparent scoring rubric, and drafts applications grounded in the applicant's
own past submissions, with page-level citations.

**Live demo:** https://grantcentralstation.streamlit.app
**Paper:** *Grant Central Station: A Customizable, AI-Augmented Web-Based App to
Consolidate Grant Discovery and Proposal Generation.* Pre-ICIS SIGDSA Symposium,
2026, prototype track. See [Citation](#citation).

## How it works

1. **Discovery.** Fetches grant listing and search pages from configured sources,
   uses a language model to extract structured opportunity records, then scores
   each against the applicant's profile.
2. **Drafting.** For a chosen grant, recovers the application's questions (from
   the funder's page where published, otherwise inferred and marked as such),
   retrieves evidence from the applicant's own documents, and drafts each section
   with citations to the pages it drew on.

One design rule runs through both: **the model reads pages; fixed code makes
decisions.** The model never assigns a score. Ranking is arithmetic over an
explicit rubric, so the same inputs give the same ranking and every score can be
explained.

Nothing assumes a particular kind of applicant. The rubric, prompts and source
queries all read from one profile, so the same tool serves a nonprofit, a
university investigator, a small business pursuing SBIR awards, or an individual
fellowship applicant.

## Quick start

Requires **Python 3.13 or newer** (tested on 3.13.5 and 3.14.3).

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt          # Windows: .venv\Scripts\pip
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
streamlit run app.py
```

Then choose a model in the sidebar.

| Setup | Model | Notes |
|---|---|---|
| **Local, private** | Ollama with `qwen3:4b` (`ollama pull qwen3:4b`) | Nothing leaves the machine. Fits entirely on an 8 GB GPU. |
| **Hosted** | OpenRouter with `particle-ai/particle-1:free` | No local GPU needed. Set `OPENROUTER_API_KEY` in secrets. Free-tier accounts are limited to 50 requests a day; one search and draft uses about 28. |
| Other | OpenAI, Google Gemini, Anthropic | Paste a key in the sidebar. |

The app warns on load if the selected model cannot be reached. Supabase is
optional: without it, search and drafting still work, but the Grant Cache and
Bookmarks tabs stay empty. See [SUPABASE_SETUP.md](SUPABASE_SETUP.md).

## Configure it for your organization

Everything applicant-specific is in `ORG_PROFILE` in
[grant_workspace/config.py](grant_workspace/config.py). It ships with neutral
placeholders; replace them before a real search, or the ranking scores generic
language.

- `applicant_type` is how a funder would describe you ("nonprofit organization",
  "principal investigator", "small business"). It is used in prompts and in any
  source query containing `{a}`.
- `eligibility_terms` are the words that signal an opportunity is open to you.
  `config.py` includes ready-made sets for research, small-business, individual
  and government applicants.

## Scoring rubric

Each grant is scored 0 to 10 on seven factors, combined as a weighted sum. The
weights are in `SCORING_WEIGHTS` in `config.py`; the app refuses to start unless
they sum to 1.

| Factor | Weight | Measures |
|---|---|---|
| Goal alignment | 0.26 | Share of the search goal's key terms the grant mentions |
| Mission alignment | 0.22 | Overlap with the organization's standing priorities |
| Applicant-type fit | 0.14 | Eligibility language matching `applicant_type` |
| Evidence alignment | 0.12 | Outcome language typical of the organization's domain |
| Deadline quality | 0.10 | Known and open, rolling, or closed |
| Funding level | 0.08 | Award size |
| Geographic fit | 0.08 | Match against the selected countries |

Geography is also a hard gate: when specific countries are selected, a grant that
mentions none of them is removed rather than ranked lower. The weights were set
heuristically; [evaluation/](evaluation/) shows the ranking is robust to them,
and how to test your own.

## Safeguards

- **Extraction returns nothing rather than guess.** Deadlines and award amounts
  are left blank unless the source states them.
- **Non-grants are rejected by rule, not by the model:** site navigation, the
  search query restated as a title, and a site's own subscription price
  presented as an award.
- **Expired grants are hidden.** A grant whose own listing shows a passed deadline
  or a closed status is excluded and counted in the search audit. Ambiguous dates
  such as `06/10/2026` only count as passed if both day and month readings are.
- **Drafting refuses to run without the organization's own documents.** Asked to
  write with no evidence, a model invents it; tested without documents, it
  produced fabricated outcome statistics and cited a report that does not exist.
- **A cloud model is never selected silently.** When one is in use, the interface
  says that grant pages, the goal, and uploaded document text go to that
  provider.

## Sources

Defined in `GRANT_SOURCES` in `config.py`, as of November 2026:

- **Searched by your goal (5):** Simpler.Grants.gov, a general web search, Terra
  Viva Grants, Proposals for NGOs, Skoll Foundation. Long goals are reduced to
  short keyword queries, because these search boxes require every word to match.
- **Standing listings (6):** Philanthropy News Digest RFPs, The Grant Portal,
  GrantWatch, Instrumentl, Kresge Foundation, Gates Foundation. Same content
  whatever the query.
- **Import only:** LinkedIn posts, pasted by URL or text in the sidebar.

Sources change without warning. GrantWatch began returning a bot challenge to
automated requests in November 2026; the app records this per run rather than
failing, and expect no results from it. GlobalGiving, UN Women, the Ford
Foundation database and DuckDuckGo were removed earlier for the same reason.

## Evaluation

[evaluation/](evaluation/) contains four reproducible analyses of the
prototype: weight sensitivity, allowable weight ranges, a discovery-accuracy
audit against live source pages, and a timed end-to-end workflow. Headline results and reproduction steps
are in [evaluation/README.md](evaluation/README.md).

## Your documents

Put PDFs in `corpus/applications/` (past applications, weighted higher in
retrieval) and `corpus/supporting/` (impact reports, evaluations, decks), or
upload them in the sidebar. Both folders are gitignored. Sidebar uploads are held
in memory for the session and never written to the database. Retrieval is
lexical, not embedding-based, which keeps the pipeline runnable on a local model.

## Deploying

Deploys to Streamlit Community Cloud from this repository. See
[DEPLOYMENT.md](DEPLOYMENT.md). Never commit `.streamlit/secrets.toml`.

## Layout

```
app.py                     Streamlit interface
grant_workspace/
  config.py                Organization profile, sources, weights, settings
  search.py                Fetching, extraction, filtering, scoring
  drafting.py              Question discovery, retrieval, drafting
  corpus.py                PDF ingestion and lexical retrieval
  llm.py                   Calls to Ollama and hosted providers
  cloud_store.py           Supabase persistence
  vector_store.py          Older import name for cloud_store, kept for compatibility
  linkedin_pipeline.py     LinkedIn post import
  models.py                Data classes
evaluation/                Sensitivity, accuracy and timing analyses, with results
scripts/verify_supabase.py Checks a Supabase setup end to end
schema.sql                 Database table and access rules
tests/                     Unit tests
```

## Tests

```bash
python -m unittest discover -s tests
```

## Citation

If you use or build on this work, please cite the paper. Citation metadata is in
[CITATION.cff](CITATION.cff); GitHub's **Cite this repository** button formats it.

## License

MIT. See [LICENSE](LICENSE).
