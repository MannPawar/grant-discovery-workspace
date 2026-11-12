"""Collect a sample of extracted grants for evaluation.

Runs the app's own per-source extraction (the same code path a search uses)
across several funding goals and saves every extracted opportunity, unranked,
with the goal it was found under. Both the weight-sensitivity analysis and the
extraction-accuracy audit read this file, so they evaluate the same sample.

    python evaluation/collect_grants.py [model]

Defaults to the configured local Ollama model. Takes several minutes per goal.
"""
from __future__ import annotations

import json
import pathlib
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grant_workspace.config import LLM_PROVIDERS  # noqa: E402
from grant_workspace.search import DEFAULT_SOURCES, SearchContext, _search_one_source, build_session  # noqa: E402

# Deliberately varied, so rankings are tested on more than one topical profile.
GOALS = [
    "after-school education programs for underserved youth",
    "community health clinics in rural areas",
    "clean water access and climate resilience",
]

MODEL = sys.argv[1] if len(sys.argv) > 1 else LLM_PROVIDERS["Ollama (Local)"]["default_model"]
LLM = {"provider": "Ollama (Local)", "model_name": MODEL, "api_key": "", "base_url": ""}
OUT = ROOT / "evaluation" / "results" / "grant_sample.json"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    session = build_session()
    records, timings = [], []

    # Resume: goals already saved by an earlier, interrupted run are kept.
    if OUT.exists():
        prior = json.loads(OUT.read_text(encoding="utf-8"))
        if prior.get("model") == MODEL:
            records, timings = prior["grants"], prior["source_timings"]
            log(f"resuming: {len(prior['goals'])} goal(s) already collected")
    done_goals = {r["goal"] for r in records}

    # Standing listings ignore the query, so their page is identical for every
    # goal. They are extracted once and the same grants are ranked against each
    # goal. Disclosed in the analysis: the model does see the goal at extraction
    # time, so this is a small simplification, and it saves roughly six minutes
    # of GPU time per goal on an 8GB card.
    standing = {t.name for t in DEFAULT_SOURCES if "{q}" not in t.url_template}
    first_goal = next((g for g in GOALS if g in done_goals), None)
    reusable = [r for r in records if r["goal"] == first_goal and r["source_name"] in standing]

    for goal in GOALS:
        if goal in done_goals:
            continue
        ctx = SearchContext(session=session, funding_goal=goal, countries=[], llm_config=LLM)
        goal_start = time.time()
        log(f"goal: {goal!r}")
        for target in DEFAULT_SOURCES:
            if target.name in standing and first_goal is not None:
                copied = [{**r, "goal": goal} for r in reusable if r["source_name"] == target.name]
                records.extend(copied)
                timings.append({"goal": goal, "source": target.name, "seconds": 0.0,
                                "grants": len(copied), "note": f"reused from {first_goal!r}"})
                log(f"  {target.name[:28]:30s} {len(copied):2d} grants  (reused, standing listing)")
                continue
            t0 = time.time()
            try:
                grants, audit = _search_one_source(target, ctx)
                note = audit.notes or ""
            except Exception as exc:  # one broken source must not end the run
                grants, note = [], f"raised {type(exc).__name__}: {exc}"
            elapsed = round(time.time() - t0, 1)
            timings.append({"goal": goal, "source": target.name, "seconds": elapsed,
                            "grants": len(grants), "note": note[:200]})
            for g in grants:
                records.append({"goal": goal, **asdict(g)})
            log(f"  {target.name[:28]:30s} {len(grants):2d} grants  {elapsed:6.1f}s")
        log(f"  goal total {time.time() - goal_start:.0f}s")
        # Saved after every goal so a long run that is interrupted still leaves
        # a usable sample, and analysis can start before the run finishes.
        done = GOALS[: GOALS.index(goal) + 1]
        OUT.write_text(json.dumps({
            "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "model": MODEL,
            "goals": done,
            "complete": len(done) == len(GOALS),
            "source_timings": timings,
            "grants": records,
        }, indent=1, ensure_ascii=False), encoding="utf-8")
        log(f"saved {len(records)} grants ({len(done)}/{len(GOALS)} goals) to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
