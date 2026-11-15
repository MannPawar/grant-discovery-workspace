"""Allowable range for each scoring weight, in the style of an LP solver's
objective-coefficient sensitivity report (e.g. Gurobi's SAObjLow / SAObjUp).

For each weight, holding every other weight fixed: the lowest and highest value
it can take before the recommendations change. Two definitions of "change":
  - the top recommended grant changes, for any of the funding goals;
  - the set of top five recommended grants changes, for any of the goals.

A grant's score is linear in each weight, and the ranking is unaffected by
scaling all weights together, so moving one weight with the others held fixed is
exactly the solver's question. The range is scanned on a fine grid with the
app's own tie-breaking (stable order).

    python evaluation/weight_ranges.py

Reads results/grant_sample.json, writes results/weight_ranges.md and .json.
"""
from __future__ import annotations

import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evaluation"))

from weight_sensitivity import FACTORS, PUBLISHED, load_goal_rows, order, totals  # noqa: E402

RESULTS = ROOT / "evaluation" / "results"
STEP = 0.001
CEILING = 2.0  # a weight still safe at this value is reported as having no upper limit


def outcome(by_goal: dict, weights: dict, k: int) -> tuple:
    """The recommendation under these weights: top grant, or top-k set, per goal."""
    out = []
    for goal in sorted(by_goal):
        rows = by_goal[goal]
        ranked = order(totals(rows, weights))
        out.append(ranked[0] if k == 1 else frozenset(ranked[:k]))
    return tuple(out)


def allowable_range(by_goal: dict, factor: str, k: int) -> tuple[float, float | None]:
    base = outcome(by_goal, PUBLISHED, k)
    w0 = PUBLISHED[factor]

    def same(v: float) -> bool:
        return outcome(by_goal, {**PUBLISHED, factor: v}, k) == base

    low = w0
    v = w0
    while v - STEP >= -1e-12:
        v = round(v - STEP, 6)
        if not same(v):
            break
        low = v
    high = w0
    v = w0
    while v + STEP <= CEILING + 1e-12:
        v = round(v + STEP, 6)
        if not same(v):
            break
        high = v
    return low, (None if high >= CEILING else high)


def main() -> None:
    # Expired grants are excluded: the app hides them, so their rank is moot.
    _, by_goal = load_goal_rows(drop_expired=True)
    rows = []
    for f in FACTORS:
        lo1, hi1 = allowable_range(by_goal, f, 1)
        lo5, hi5 = allowable_range(by_goal, f, 5)
        rows.append({"factor": f, "weight": PUBLISHED[f],
                     "top1_low": lo1, "top1_high": hi1, "top5_low": lo5, "top5_high": hi5})
    (RESULTS / "weight_ranges.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    md = render(rows, sum(len(r) for r in by_goal.values()), len(by_goal))
    (RESULTS / "weight_ranges.md").write_text(md, encoding="utf-8")
    print(md)


NAMES = {"goal_alignment": "Goal alignment", "mission_alignment": "Mission alignment",
         "applicant_fit": "Applicant-type fit", "evidence_alignment": "Evidence alignment",
         "deadline_quality": "Deadline quality", "funding_level": "Funding level",
         "location_alignment": "Geographic fit"}


def fmt(lo: float, hi: float | None) -> str:
    return f"{lo:.2f} to {'no limit' if hi is None else f'{hi:.2f}'}"


def render(rows: list[dict], n: int, goals: int) -> str:
    out = ["# Allowable weight ranges", "",
           f"{n} grants extracted live across {goals} funding goals. Each weight moved "
           "alone, every other weight held at its published value.", "",
           "| Factor | Weight | Top recommendation unchanged for | Top five unchanged for |",
           "|---|---|---|---|"]
    for r in rows:
        out.append(f"| {NAMES[r['factor']]} | {r['weight']:.2f} | "
                   f"{fmt(r['top1_low'], r['top1_high'])} | {fmt(r['top5_low'], r['top5_high'])} |")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    main()
