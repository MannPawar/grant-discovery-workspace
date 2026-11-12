"""How long does the system's part of the grant workflow take?

Answers the reviewers' question about the five-minute claim by timing the two
system stages end to end, with each stage and every model call recorded:

  1. Discovery: the app's own search_and_rank_grants over every configured
     source: fetch, model extraction, ranking.
  2. Drafting: build_proposal_draft for the top-ranked grant: question
     discovery, then one generated section per question.

Human steps (typing the goal, reviewing the shortlist, choosing a grant,
editing the draft, submitting) are listed in the report but NOT timed here;
those belong to a user study, not a script.

Drafting refuses to run without source documents. Real organizational documents
would bring identifying data into this anonymized project, so drafting is timed
against a small in-memory placeholder corpus, labelled as such. Retrieval is
lexical, so corpus size has little effect on timing; model calls dominate. The
draft's content is not evaluated or used anywhere.

    python evaluation/timed_workflow.py ["funding goal"] [model]
"""
from __future__ import annotations

import json
import pathlib
import platform
import sys
import time
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import grant_workspace.llm as llm_module  # noqa: E402
from grant_workspace import drafting, search  # noqa: E402
from grant_workspace.config import LLM_PROVIDERS, MAX_RESULTS  # noqa: E402
from grant_workspace.models import CorpusChunk  # noqa: E402

GOAL = sys.argv[1] if len(sys.argv) > 1 else "community health clinics in rural areas"
MODEL = sys.argv[2] if len(sys.argv) > 2 else LLM_PROVIDERS["Ollama (Local)"]["default_model"]
LLM = {"provider": "Ollama (Local)", "model_name": MODEL, "api_key": "", "base_url": ""}
RESULTS = ROOT / "evaluation" / "results"

# Placeholder corpus. Synthetic and labelled so; exists only so drafting runs.
PLACEHOLDER = [
    ("placeholder_past_application.pdf", "applications", 1.15,
     "Program Description. The organization operates community programs and reports "
     "outcomes annually to funders. Staff deliver services through partnerships with "
     "local providers, with monitoring by a program manager."),
    ("placeholder_past_application.pdf", "applications", 1.15,
     "Budget Narrative. Funds support staff time, program materials, and evaluation. "
     "The organization has managed restricted grants and reports expenditure quarterly."),
    ("placeholder_impact_report.pdf", "supporting", 1.0,
     "Impact Summary. The annual report describes services delivered, partners engaged, "
     "and lessons learned, with a plan for sustaining activities after grant funding."),
]

calls: list[dict] = []


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def timed_call(stage: str, fn):
    def wrapper(*args, **kwargs):
        t0 = time.time()
        out = fn(*args, **kwargs)
        calls.append({"stage": stage, "seconds": round(time.time() - t0, 2)})
        return out
    return wrapper


def main() -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    sources: list[dict] = []

    # Instrument without changing app code: wrap the per-source search and the
    # model entry points, then run the app's own functions unmodified.
    real_source = search._search_one_source
    real_agent_call = search._agent_call
    real_call_llm = llm_module.call_llm

    def source_wrapper(target, context):
        before = len(calls)
        t0 = time.time()
        grants, record = real_source(target, context)
        total = time.time() - t0
        model_s = sum(c["seconds"] for c in calls[before:])
        sources.append({"source": target.name, "seconds": round(total, 1),
                        "model_seconds": round(model_s, 1), "model_calls": len(calls) - before,
                        "grants": len(grants), "note": (record.notes or "")[:160]})
        log(f"  {target.name[:28]:30s} {len(grants):2d} grants {total:6.1f}s "
            f"(model {model_s:5.1f}s, {len(calls) - before} call(s))")
        return grants, record

    search._search_one_source = source_wrapper
    search._agent_call = timed_call("extraction", real_agent_call)

    log(f"discovery: {GOAL!r} on {MODEL}")
    t0 = time.time()
    results, _records = search.search_and_rank_grants(GOAL, countries=[], llm_config=LLM,
                                                      include_stored=False)
    discovery_s = time.time() - t0
    fetch_and_parse_s = sum(s["seconds"] - s["model_seconds"] for s in sources)
    log(f"discovery done: {len(results)} ranked grants in {discovery_s:.0f}s")

    search._search_one_source = real_source
    search._agent_call = real_agent_call

    drafting_report = None
    if results:
        top = results[0]
        corpus = [CorpusChunk(text=t, source_file=f, collection_name=c, priority=p,
                              section_title=t.split(".")[0]) for f, c, p, t in PLACEHOLDER]
        llm_module.call_llm = timed_call("drafting", real_call_llm)
        log(f"drafting: {top.title[:70]!r}")
        t1 = time.time()
        draft = drafting.build_proposal_draft(top, GOAL, corpus_chunks=corpus, llm_config=LLM)
        drafting_s = time.time() - t1
        llm_module.call_llm = real_call_llm
        sections = len(draft.sections or [])
        draft_calls = [c for c in calls if c["stage"] == "drafting"]
        drafting_report = {
            "grant": top.title, "seconds": round(drafting_s, 1), "sections": sections,
            "model_calls": len(draft_calls),
            "model_seconds": round(sum(c["seconds"] for c in draft_calls), 1),
            "question_discovery_seconds": draft_calls[0]["seconds"] if draft_calls else None,
        }
        log(f"drafting done: {sections} section(s) in {drafting_s:.0f}s")

    extraction_calls = [c for c in calls if c["stage"] == "extraction"]
    payload = {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "machine": {"platform": platform.platform(), "python": platform.python_version()},
        "model": MODEL, "provider": "Ollama (Local)", "goal": GOAL,
        "discovery": {
            "seconds": round(discovery_s, 1), "ranked_results": len(results), "shown_max": MAX_RESULTS,
            "model_calls": len(extraction_calls),
            "model_seconds": round(sum(c["seconds"] for c in extraction_calls), 1),
            "fetch_parse_rank_seconds": round(discovery_s - sum(c["seconds"] for c in extraction_calls), 1),
            "fetch_and_parse_seconds_in_sources": round(fetch_and_parse_s, 1),
            "sources": sources,
        },
        "drafting": drafting_report,
        "placeholder_corpus": True,
    }
    (RESULTS / "timed_workflow.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    report = render(payload)
    (RESULTS / "timed_workflow.md").write_text(report, encoding="utf-8")
    print(report)


def mmss(s: float) -> str:
    return f"{int(s // 60)}:{int(round(s % 60)):02d}"


def render(p: dict) -> str:
    d, dr = p["discovery"], p["drafting"]
    total = d["seconds"] + (dr["seconds"] if dr else 0)
    out = ["# Timed workflow", "",
           f"Measured {p['measured_at']} on `{p['model']}` via {p['provider']} "
           f"({p['machine']['platform']}). Goal: \"{p['goal']}\". One end-to-end run.", "",
           "## System time", "",
           "| Stage | Time | Model calls | Of which model time |", "|---|---|---|---|",
           f"| Discovery: search {len(d['sources'])} sources, extract, rank | {mmss(d['seconds'])} | "
           f"{d['model_calls']} | {mmss(d['model_seconds'])} |"]
    if dr:
        out.append(f"| Drafting: discover questions, write {dr['sections']} sections | {mmss(dr['seconds'])} | "
                   f"{dr['model_calls']} | {mmss(dr['model_seconds'])} |")
    out += [f"| **Total system time** | **{mmss(total)}** | | |", "",
            f"Discovery returned {d['ranked_results']} ranked grants. Model inference accounts for "
            f"{d['model_seconds'] / d['seconds']:.0%} of discovery time; fetching, cleaning and "
            "ranking account for the rest.", ""]
    if dr:
        out += [f"Drafting ran for \"{dr['grant'][:80]}\" against a placeholder corpus (timing only).", ""]
    out += ["## Per source", "", "| Source | Grants | Time | Model calls |", "|---|---|---|---|"]
    out += [f"| {s['source']} | {s['grants']} | {s['seconds']}s | {s['model_calls']} |" for s in d["sources"]]
    out += ["", "## Who does what", "",
            "| Step | Done by | Timed here |", "|---|---|---|",
            "| Enter funding goal, optional country filter | Person | No |",
            "| Search sources, extract grants, score and rank | System | Yes |",
            "| Review ranked shortlist, choose a grant | Person | No |",
            "| Discover application questions, draft each section with citations | System | Yes |",
            "| Review and edit draft, check cited sources | Person | No |",
            "| Submit to funder | Person | No |"]
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
