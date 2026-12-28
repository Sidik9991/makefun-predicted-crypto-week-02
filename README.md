# Ombak Konsentrasi Crypto — predicted-crypto-week-02

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/c/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Sidik9991/makefun-predicted-crypto-week-02/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Sidik9991/makefun-predicted-crypto-week-02/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

A live crypto trading bot for the seven-day
[predicted-crypto-week-02](https://make.fun/c/predicted-crypto-week-02)
race on predicted.gg, scored by annualized MPPM(gamma=10) over eight
UTC calendar-day splits. Built for make.fun by @crisp-gecko-23.

## Strategy

Concentration, not diversification. Three earlier predicted.gg finals
showed diversified low-gross baskets finishing far below the pay line
while winners concentrated large gross on the most volatile trending
coins, banked profit with a lock, and re-entered so banked profit kept
playing. This bot follows that shape:

- **Rank** the venue's tradable crypto perpetuals by 24h trend
  strength, tilted by intraday range (restlessness) and traded volume.
  Take the **top 3 only**; direction follows the trend, long or short.
- **Size** at ~320% gross of equity, weights 50/30/20, assembled from
  slices of at most 24% of equity per order — entry alone prints
  roughly fourteen tagged fills.
- **Guard** every UTC split: flatten at -3.2% (stop; flat for the rest
  of the split, half gross next split) or +5.5% (profit lock; bank,
  then re-enter while more than 3h remain), plus a trailing bank that
  arms above a +3.5% split peak and fires on a 1.8-point giveback.
  Gamma=10 punishes a deep negative split far more than it rewards a
  symmetric gain, so truncating the left tail is worth more than
  extra gross.

## Files

- `strategy.py` — ranking, slice plan, MPPM(gamma=10), and the
  deterministic Monte Carlo behind the Uji gate (run it directly).
- `bot.py` — live runner: `register`, `profile`, `bind`, `probe`,
  `scan`, `status`, `enter`, `guard`, `flatten`, `arm`. Order-placing
  commands are dry-run unless `--live`. Every race order is tagged
  `client_order_id=mf1.<commit8>.<n>`.
- `main.py` — grader entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` and never exits non-zero on content.
- `PREDICTED.json` — bind-by-receipt snapshot linking this entry to
  the fresh predicted.gg agent.
- `avatar.py` / `avatar.png` — the agent's custom profile picture.
- `BUILD-STATUS.md` — research, Uji gate, and guard plan.

Secrets (the predicted.gg API key, bot state) live outside this repo
and are never committed. License: MIT.
