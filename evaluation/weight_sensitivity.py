"""How much does the ranking depend on the particular scoring weights?

The default weights in config.SCORING_WEIGHTS were set heuristically during
development, not fitted to data. This script asks how much that choice matters
by re-ranking a real sample of extracted grants under many alternative weight
vectors and measuring how far each ranking moves from the default one.

Because the total is a weighted sum of per-factor scores, each grant's factor
scores are computed once and only the weights vary.

    python evaluation/weight_sensitivity.py

Reads evaluation/results/grant_sample.json (from collect_grants.py), writes
weight_sensitivity.json and weight_sensitivity.md alongside it.
"""
from __future__ import annotations

import json
import pathlib
import random
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grant_workspace.config import SCORING_WEIGHTS  # noqa: E402
from grant_workspace.models import GrantOpportunity  # noqa: E402
from grant_workspace.search import rank_opportunity  # noqa: E402

RESULTS = ROOT / "evaluation" / "results"
FACTORS = list(SCORING_WEIGHTS)
SEED = 20261111
N_RANDOM = 2000
TOP_K = (1, 3, 5)


# --------------------------------------------------------------------------- #
# Ranking utilities
# --------------------------------------------------------------------------- #

def totals(rows: list[dict], weights: dict[str, float]) -> list[float]:
    return [sum(r[f] * weights[f] for f in FACTORS) for r in rows]


def order(scores: list[float]) -> list[int]:
    """Indices best-first. Ties keep sample order, as a stable sort does in the app."""
    return sorted(range(len(scores)), key=lambda i: -scores[i])


def kendall_tau_b(x: list[float], y: list[float]) -> float:
    """Tau-b between two score vectors, tie-corrected. Small n, so O(n^2) is fine."""
    n = len(x)
    concordant = discordant = ties_x = ties_y = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx, dy = x[i] - x[j], y[i] - y[j]
            if dx == 0 and dy == 0:
                continue
            if dx == 0:
                ties_x += 1
            elif dy == 0:
                ties_y += 1
            elif dx * dy > 0:
                concordant += 1
            else:
                discordant += 1
    denom = ((concordant + discordant + ties_x) * (concordant + discordant + ties_y)) ** 0.5
    return (concordant - discordant) / denom if denom else 1.0


def top_overlap(base_order: list[int], other_order: list[int], k: int) -> float:
    k = min(k, len(base_order))
    return len(set(base_order[:k]) & set(other_order[:k])) / k if k else 1.0


def normalise(w: dict[str, float]) -> dict[str, float]:
    s = sum(w.values())
    return {f: v / s for f, v in w.items()}


def dirichlet(rng: random.Random, alphas: list[float]) -> dict[str, float]:
    draws = [rng.gammavariate(a, 1.0) for a in alphas]
    return normalise(dict(zip(FACTORS, draws)))


# --------------------------------------------------------------------------- #
# Scenarios
# --------------------------------------------------------------------------- #

def scenarios(rng: random.Random) -> dict[str, list[dict[str, float]]]:
    base = dict(SCORING_WEIGHTS)
    out: dict[str, list[dict[str, float]]] = {}

    for f in FACTORS:
        for label, scale in (("halved", 0.5), ("raised 50%", 1.5), ("removed", 0.0)):
            w = dict(base)
            w[f] = base[f] * scale
            out[f"{f} {label}"] = [normalise(w)]

    out["equal weights"] = [{f: 1 / len(FACTORS) for f in FACTORS}]

    # Local: random vectors centred on the defaults, typically within ~20% of
    # each weight. Tests whether small disagreements about the weights matter.
    local_alpha = [base[f] * 60 for f in FACTORS]
    out["local perturbation (~±20%)"] = [dirichlet(rng, local_alpha) for _ in range(N_RANDOM)]

    # Global: any weighting at all. A floor for how stable the ranking can be
    # when the weights carry no information.
    out["arbitrary weights"] = [dirichlet(rng, [1.0] * len(FACTORS)) for _ in range(N_RANDOM)]
    return out


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def load_goal_rows() -> tuple[dict, dict[str, list[dict]]]:
    sample = json.loads((RESULTS / "grant_sample.json").read_text(encoding="utf-8"))
    by_goal: dict[str, list[dict]] = {}
    seen: set[tuple[str, str, str]] = set()
    fields = set(GrantOpportunity.__dataclass_fields__)

    for rec in sample["grants"]:
        goal = rec["goal"]
        key = (goal, rec["title"].strip().lower(), rec["source_url"].strip().lower())
        if key in seen:
            continue
        seen.add(key)
        rec = dict(rec)
        # Grants extracted before the scoring fix stored the listing-page excerpt
        # ahead of their own fields in raw_text, which gave every grant on a page
        # identical goal-alignment evidence. Keep only the grant-specific part
        # (the extracted JSON), so old and new records are scored the same way.
        raw = rec.get("raw_text", "")
        if "\n\n{" in raw:
            rec["raw_text"] = raw[raw.index("\n\n{") + 2:]
        grant = GrantOpportunity(**{k: v for k, v in rec.items() if k in fields})
        # countries=[] matches the app's default (Global / International), so
        # the geographic hard gate is off and only the weights decide order.
        scored = rank_opportunity(grant, goal, [])
        by_goal.setdefault(goal, []).append(
            {"title": grant.title, "source": grant.source_name, **scored.scoring_breakdown}
        )
    return sample, by_goal


def main() -> None:
    sample, by_goal = load_goal_rows()
    rng = random.Random(SEED)
    scen = scenarios(rng)

    factor_spread = {}
    for f in FACTORS:
        values = [r[f] for rows in by_goal.values() for r in rows]
        factor_spread[f] = {
            "mean": round(statistics.fmean(values), 2),
            "sd": round(statistics.pstdev(values), 2),
            "distinct_values": len(set(values)),
        }

    results: dict[str, dict] = {}
    for name, weight_sets in scen.items():
        taus, overlaps = [], {k: [] for k in TOP_K}
        for weights in weight_sets:
            for rows in by_goal.values():
                if len(rows) < 3:
                    continue
                base_scores = totals(rows, SCORING_WEIGHTS)
                new_scores = totals(rows, weights)
                taus.append(kendall_tau_b(base_scores, new_scores))
                bo, no = order(base_scores), order(new_scores)
                for k in TOP_K:
                    overlaps[k].append(top_overlap(bo, no, k))
        results[name] = {
            "tau_mean": round(statistics.fmean(taus), 3),
            "tau_min": round(min(taus), 3),
            **{f"top{k}_overlap": round(statistics.fmean(v), 3) for k, v in overlaps.items()},
        }

    payload = {
        "sample": {
            "model": sample["model"],
            "collected_at": sample["collected_at"],
            "goals": {g: len(rows) for g, rows in by_goal.items()},
        },
        "default_weights": SCORING_WEIGHTS,
        "factor_spread": factor_spread,
        "scenarios": results,
    }
    (RESULTS / "weight_sensitivity.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    (RESULTS / "weight_sensitivity.md").write_text(report(payload), encoding="utf-8")
    print(report(payload))


def report(p: dict) -> str:
    lines = ["# Weight sensitivity", ""]
    n = sum(p["sample"]["goals"].values())
    lines.append(
        f"{n} unique extracted grants across {len(p['sample']['goals'])} funding goals, "
        f"model `{p['sample']['model']}`, collected {p['sample']['collected_at']}. "
        "Rankings compared within each goal, against the default weights. "
        "Geographic gate off (the app's default selection)."
    )
    lines += ["", "## How much each factor varies across the sample", "",
              "A factor that barely varies cannot reorder grants, whatever its weight.", "",
              "| Factor | Default weight | Mean | SD | Distinct values |",
              "|---|---|---|---|---|"]
    for f, s in p["factor_spread"].items():
        lines.append(f"| {f} | {p['default_weights'][f]:.2f} | {s['mean']} | {s['sd']} | {s['distinct_values']} |")

    lines += ["", "## Ranking stability under alternative weights", "",
              "Kendall's tau-b of 1.0 is an identical ordering. Top-k overlap is the share of the "
              "default top k that remains in the alternative top k.", "",
              "| Scenario | Mean tau | Worst tau | Top-1 kept | Top-3 overlap | Top-5 overlap |",
              "|---|---|---|---|---|---|"]
    for name, r in p["scenarios"].items():
        lines.append(f"| {name} | {r['tau_mean']} | {r['tau_min']} | {r['top1_overlap']:.0%} | "
                     f"{r['top3_overlap']:.0%} | {r['top5_overlap']:.0%} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
