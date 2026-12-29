#!/usr/bin/env python3
"""Sizing and selection maths for a three-name crypto perp book.

The race this feeds runs for a week and is scored split by split
(UTC days) with a risk-averse mean (gamma ten). That scoring shape
drives every choice below:

* breadth is deliberately tiny -- three names, weighted 50/30/20 --
  because earlier editions of this format paid the concentrated
  right tail, not the diversified middle;
* gross sits at 320% of equity, assembled in slices no larger than
  24% of equity so a single order never dominates the book and the
  entry itself generates a healthy count of tagged fills;
* each split has hard exits (see the constants): a stop that keeps
  the book flat until the next split and halves the following one,
  a profit lock that banks and may re-enter, and a trailing bank
  once a split has run far enough.

Selection ranks tradable perpetuals by the size of their 24h move,
nudged up when the day's range shows two-way churn and when traded
volume says the market is real. Direction is simply the sign of the
move; there is no hedge leg.

Run as a script, the module prints a seeded simulation comparing
this shape against cash, a diversified book, other gross levels,
and the same gross with the guard switched off.
"""
from __future__ import annotations

import math
import random
import statistics

# Used only when the venue instrument list cannot be read; normally
# the bot discovers tradable bases live and intersects them with the
# public ticker feed before ranking anything.
BACKUP_BASES = (
    "BTC", "ETH", "SOL", "XRP", "NEAR", "HYPE",
    "ZEC", "DOGE", "ADA", "LINK", "AVAX", "SUI",
)
# Backwards-compatible alias for callers written against the old name.
FALLBACK_BASES = list(BACKUP_BASES)

PICKS = 3
TOP_N = PICKS
WEIGHTS = (0.50, 0.30, 0.20)
GROSS = 3.20
SLICE = 0.24
STOP_SPLIT = -0.032
LOCK_SPLIT = 0.055
TRAIL_PEAK = 0.035
TRAIL_GIVEBACK = 0.018
REENTRY_MIN_HOURS = 3.0


def perp_symbol(base: str) -> str:
    """Venue symbol for a base asset's perpetual contract."""
    return base.upper() + "-PERP.HYPERLIQUID"


def trend_score(change_24h: float, range_24h: float,
                volume_usd: float) -> float:
    """Score one name: |move| with churn and liquidity tilts.

    A day that travelled a long way inside its own range (range much
    larger than the net move) is two-way traffic, which suits a
    bank-and-re-enter guard, so it earns up to +35%. Volume adds a
    slower logarithmic tilt (up to +30%) so a stale thin print
    cannot outrank a liquid mover on noise alone.
    """
    move = abs(change_24h)
    if move <= 0.0:
        return 0.0
    churn_ratio = min(range_24h / move, 3.0) / 3.0
    liquidity = min(math.log10(max(volume_usd, 1.0)) / 9.0, 1.0)
    return move * (0.75 + 0.35 * churn_ratio) * (0.85 + 0.30 * liquidity)


def rank_bases(rows: list[dict]) -> list[dict]:
    """Return the strongest PICKS rows, annotated with score/side."""
    annotated = []
    for row in rows:
        change = float(row.get("change_24h") or 0.0)
        if change == 0.0:
            continue
        entry = dict(row)
        entry["change_24h"] = change
        entry["score"] = trend_score(
            change,
            float(row.get("range_24h") or 0.0),
            float(row.get("volume_usd") or 0.0),
        )
        entry["side"] = "buy" if change > 0 else "sell"
        annotated.append(entry)
    annotated.sort(key=lambda item: item["score"], reverse=True)
    return annotated[:PICKS]


def slice_plan(equity: float, picks: list[dict],
               gross: float = GROSS,
               slice_frac: float = SLICE) -> list[tuple[str, str, float]]:
    """Split each pick's target notional into capped order slices."""
    orders: list[tuple[str, str, float]] = []
    cap = max(slice_frac, 0.001) * equity
    for pick, weight in zip(picks, WEIGHTS):
        remaining = gross * weight * equity
        while remaining > 1.0:
            chunk = min(remaining, cap)
            orders.append((perp_symbol(pick["base"]), pick["side"], chunk))
            remaining -= chunk
    return orders


def mppm_gamma10(split_returns: list[float]) -> float:
    """Annualised risk-averse mean of split returns, gamma = 10.

    Cash scores zero by construction; a split at or below -100%
    returns a floor value instead of raising, so simulations can
    carry ruined paths without special-casing.
    """
    if not split_returns:
        return 0.0
    gamma = 10.0
    total = 0.0
    for ret in split_returns:
        if 1.0 + ret <= 0.0:
            return -100.0
        total += (1.0 + ret) ** (1.0 - gamma)
    mean_term = total / len(split_returns)
    return (365.0 / (1.0 - gamma)) * math.log(mean_term)


def _simulate_race(rng: random.Random, gross: float, names: int,
                   guarded: bool, splits: int = 8) -> list[float]:
    """One simulated week of correlated momentum splits.

    Picked names keep a small persistence drift. Book volatility has
    an idiosyncratic part that shrinks with name count plus a common
    floor that does not. Roughly one split in sixteen draws a
    cascade shock. With the guard on, splits truncate at the stop /
    lock / trailing levels (with slippage), gross halves for the
    split after a stop, and a locked split re-enters for its
    remainder instead of sitting on banked profit.
    """
    results: list[float] = []
    scale = 1.0
    for _ in range(splits):
        drift = 0.0045
        vol = 0.034 / math.sqrt(names) + 0.017
        shock = rng.gauss(0.0, 1.0)
        if rng.random() < 0.06:
            shock -= rng.uniform(1.5, 3.0)
        ret = gross * scale * (drift + vol * shock)
        if guarded:
            if ret <= STOP_SPLIT:
                results.append(STOP_SPLIT - rng.uniform(0.0, 0.006))
                scale = 0.5
                continue
            if ret >= LOCK_SPLIT:
                remainder = 0.45 * gross * scale * (
                    drift + vol * rng.gauss(0.0, 1.0))
                ret = max(LOCK_SPLIT + remainder, LOCK_SPLIT - 0.010)
            elif ret >= TRAIL_PEAK:
                ret = max(ret - TRAIL_GIVEBACK * rng.random(),
                          TRAIL_PEAK - TRAIL_GIVEBACK)
            scale = 1.0
        results.append(max(ret, -0.60))
    return results


def monte_carlo(paths: int = 60000, seed: int = 20261229) -> dict:
    """Seeded comparison of book shapes under the race scoring."""
    rng = random.Random(seed)
    shapes = {
        "cash (par)": lambda: [0.0] * 8,
        "diversified 70% gross, 12 names, no guard":
            lambda: _simulate_race(rng, 0.70, 12, False),
        "concentrated 220% gross, 3 names, guard":
            lambda: _simulate_race(rng, 2.20, PICKS, True),
        "CHOSEN 320% gross, 3 names, guard":
            lambda: _simulate_race(rng, GROSS, PICKS, True),
        "concentrated 420% gross, 3 names, guard":
            lambda: _simulate_race(rng, 4.20, PICKS, True),
        "CHOSEN gross, no guard":
            lambda: _simulate_race(rng, GROSS, PICKS, False),
    }
    report = {}
    for label, generate in shapes.items():
        scores, totals = [], []
        for _ in range(paths):
            splits = generate()
            scores.append(mppm_gamma10(splits))
            totals.append(math.prod(1.0 + r for r in splits) - 1.0)
        scores.sort()
        totals.sort()
        report[label] = {
            "median_mppm": statistics.median(scores),
            "p_beat_par": sum(1 for s in scores if s > 0) / paths,
            "p_mppm_gt2": sum(1 for s in scores if s > 2) / paths,
            "p_mppm_gt5": sum(1 for s in scores if s > 5) / paths,
            "median_total": statistics.median(totals),
            "p05_total": totals[int(0.05 * paths)],
            "p95_total": totals[int(0.95 * paths)],
        }
    return report


def _print_report() -> None:
    for label, stats in monte_carlo().items():
        print(
            f"{label:46s} medianMPPM={stats['median_mppm']:+.3f} "
            f"P(par)={stats['p_beat_par']:.3f} "
            f"P(>2)={stats['p_mppm_gt2']:.3f} "
            f"P(>5)={stats['p_mppm_gt5']:.3f} "
            f"medTot={stats['median_total'] * 100:+.2f}% "
            f"p05={stats['p05_total'] * 100:+.2f}% "
            f"p95={stats['p95_total'] * 100:+.2f}%"
        )


if __name__ == "__main__":
    _print_report()
