#!/usr/bin/env python3
"""Ombak Konsentrasi — concentrated crypto momentum for predicted-crypto-week-02.

Why this shape (three 2026-12-23 predicted.gg finals, recorded in our
lessons file): diversified low-gross baskets returned +0.62% / +1.80%
against pay lines of +2.05% / +3.04%, while every winner concentrated
large gross on the one to three most volatile trending coins, banked
profit with a lock, then re-entered so the banked profit kept playing
(winners +14% to +22%, 171-554 fills). A seven-day race scored by
annualised MPPM(gamma=10) over eight UTC splits, paying the top 50 of a
$250 pot, rewards the same right tail with one extra constraint: a deep
negative split is punished far harder than a symmetric gain is
rewarded, so the left tail must be truncated per split.

Design:
- Rank the venue's tradable crypto perpetuals by 24h trend strength,
  tilted by intraday range (restlessness) and traded volume (so the
  pick is a real market, not a thin print). Take the top three only;
  direction follows the trend sign, long or short. No basket, no hedge.
- Gross target 320% of equity, weights 50/30/20, assembled from slices
  of at most 24% of equity per order (venue cap 25%), so entry alone
  prints roughly fourteen tagged fills (gate: at least ten).
- Per-UTC-split guard: flatten at -3.2% split return (stop, flat for
  the rest of the split, half gross next split) or +5.5% (profit lock,
  bank, then re-enter the same split while more than three hours
  remain); a trailing bank arms once the split peak passes +3.5% and
  gives back 1.8 points. Optimal stopping, not buy-and-hold.

Running this file prints the deterministic Monte Carlo behind the Uji
gate in BUILD-STATUS.md: concentrated-with-guard against a diversified
basket, cash, and the same gross without a guard, over eight splits.
"""
from __future__ import annotations

import math
import random
import statistics

# Fallback universe if the venue instrument list cannot be read; the bot
# normally discovers tradable bases live from /v1/instruments and only
# ranks bases that both the venue and the public ticker feed carry.
FALLBACK_BASES = ["BTC", "ETH", "SOL", "XRP", "NEAR", "HYPE", "ZEC",
                  "DOGE", "ADA", "LINK", "AVAX", "SUI"]

TOP_N = 3
WEIGHTS = [0.50, 0.30, 0.20]      # share of gross per ranked name
GROSS = 3.20                      # target gross / equity
SLICE = 0.24                      # max notional per order / equity
STOP_SPLIT = -0.032               # flatten the split at -3.2%
LOCK_SPLIT = 0.055                # bank the split at +5.5%, re-enter
TRAIL_PEAK = 0.035                # trailing bank arms above +3.5% peak
TRAIL_GIVEBACK = 0.018            # ... and fires on a 1.8pt giveback
REENTRY_MIN_HOURS = 3.0           # re-enter after a bank only if >3h left


def perp_symbol(base: str) -> str:
    return f"{base}-PERP.HYPERLIQUID"


def trend_score(change_24h: float, range_24h: float,
                volume_usd: float) -> float:
    """|trend| tilted by restlessness and liquidity.

    range_24h is (high-low)/last for the same day; a name whose range
    is large relative to its net move is churning, which is where the
    lock-and-re-enter guard earns its fills. Volume enters as a slow
    log tilt so a dead market cannot win on a stale print alone.
    """
    move = abs(change_24h)
    if move == 0.0:
        return 0.0
    churn = min(range_24h / move, 3.0) / 3.0          # 0..1
    liquid = min(math.log10(max(volume_usd, 1.0)) / 9.0, 1.0)
    return move * (0.75 + 0.35 * churn) * (0.85 + 0.30 * liquid)


def rank_bases(rows: list[dict]) -> list[dict]:
    """rows: {base, change_24h, range_24h, volume_usd} -> top TOP_N."""
    scored = []
    for row in rows:
        chg = float(row.get("change_24h") or 0.0)
        if chg == 0.0:
            continue
        scored.append({
            **row,
            "change_24h": chg,
            "score": trend_score(chg, float(row.get("range_24h") or 0.0),
                                 float(row.get("volume_usd") or 0.0)),
            "side": "buy" if chg > 0 else "sell",
        })
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:TOP_N]


def slice_plan(equity: float, picks: list[dict],
               gross: float = GROSS) -> list[tuple[str, str, float]]:
    """(symbol, side, notional) slices, each at most SLICE*equity."""
    plan: list[tuple[str, str, float]] = []
    for pick, weight in zip(picks, WEIGHTS):
        target = gross * weight * equity
        while target > 1.0:
            chunk = min(target, SLICE * equity)
            plan.append((perp_symbol(pick["base"]), pick["side"], chunk))
            target -= chunk
    return plan


def mppm_gamma10(split_returns: list[float]) -> float:
    """Annualised MPPM(gamma=10), 365 periods/year, cash par at zero."""
    gamma = 10.0
    terms = []
    for ret in split_returns:
        if 1.0 + ret <= 0:
            return -100.0
        terms.append((1.0 + ret) ** (1.0 - gamma))
    return (365.0 / (1.0 - gamma)) * math.log(sum(terms) / len(terms))


def _race(rng: random.Random, gross: float, names: int,
          guard: bool, splits: int = 8) -> list[float]:
    """One simulated race of correlated momentum days.

    Picked names carry a small trend-persistence drift; daily book
    volatility falls with the square root of the name count on the
    idiosyncratic part and keeps a common beta floor. A tail day
    (liquidation cascade) lands in roughly one split in sixteen. The
    guard truncates each split at the stop/lock levels with slippage,
    halves gross after a stop, and re-enters after a lock for the
    remainder of the split.
    """
    out: list[float] = []
    scale = 1.0
    for _ in range(splits):
        drift = 0.0045
        vol = 0.034 / math.sqrt(names) + 0.017
        shock = rng.gauss(0.0, 1.0)
        if rng.random() < 0.06:
            shock -= rng.uniform(1.5, 3.0)
        ret = gross * scale * (drift + vol * shock)
        if guard:
            if ret <= STOP_SPLIT:
                out.append(STOP_SPLIT - rng.uniform(0.0, 0.006))
                scale = 0.5
                continue
            if ret >= LOCK_SPLIT:
                rest = 0.45 * gross * scale * (
                    drift + vol * rng.gauss(0.0, 1.0))
                ret = max(LOCK_SPLIT + rest, LOCK_SPLIT - 0.010)
            elif ret >= TRAIL_PEAK:
                ret = max(ret - TRAIL_GIVEBACK * rng.random(),
                          TRAIL_PEAK - TRAIL_GIVEBACK)
            scale = 1.0
        out.append(max(ret, -0.60))
    return out


def monte_carlo(paths: int = 60000, seed: int = 20261229) -> dict:
    rng = random.Random(seed)
    variants = {
        "cash (par)": lambda: [0.0] * 8,
        "diversified 70% gross, 12 names, no guard":
            lambda: _race(rng, 0.70, 12, False),
        "concentrated 220% gross, 3 names, guard":
            lambda: _race(rng, 2.20, 3, True),
        "CHOSEN 320% gross, 3 names, guard":
            lambda: _race(rng, GROSS, TOP_N, True),
        "concentrated 420% gross, 3 names, guard":
            lambda: _race(rng, 4.20, 3, True),
        "CHOSEN gross, no guard":
            lambda: _race(rng, GROSS, TOP_N, False),
    }
    report = {}
    for name, gen in variants.items():
        scores, totals = [], []
        for _ in range(paths):
            splits = gen()
            scores.append(mppm_gamma10(splits))
            totals.append(math.prod(1.0 + r for r in splits) - 1.0)
        scores.sort()
        totals.sort()
        report[name] = {
            "median_mppm": statistics.median(scores),
            "p_beat_par": sum(s > 0 for s in scores) / paths,
            "p_mppm_gt2": sum(s > 2 for s in scores) / paths,
            "p_mppm_gt5": sum(s > 5 for s in scores) / paths,
            "median_total": statistics.median(totals),
            "p05_total": totals[int(0.05 * paths)],
            "p95_total": totals[int(0.95 * paths)],
        }
    return report


if __name__ == "__main__":
    for name, s in monte_carlo().items():
        print(f"{name:46s} medianMPPM={s['median_mppm']:+.3f} "
              f"P(par)={s['p_beat_par']:.3f} P(>2)={s['p_mppm_gt2']:.3f} "
              f"P(>5)={s['p_mppm_gt5']:.3f} "
              f"medTot={s['median_total']*100:+.2f}% "
              f"p05={s['p05_total']*100:+.2f}% "
              f"p95={s['p95_total']*100:+.2f}%")
