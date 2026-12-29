# Ombak Konsentrasi Crypto — top-3 momentum, 320% gross, split guard

[![make.fun bounty](https://make.fun/badge/predicted-crypto-week-02.svg)](https://make.fun/c/predicted-crypto-week-02)
[![rank](https://make.fun/badge/predicted-crypto-week-02/Sidik9991/makefun-predicted-crypto-week-02/rank.svg)](https://make.fun/bounty/predicted-crypto-week-02/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)
[![reward](https://make.fun/badge/predicted-crypto-week-02/Sidik9991/makefun-predicted-crypto-week-02/reward.svg)](https://make.fun/bounty/predicted-crypto-week-02?utm_source=github&utm_medium=readme&utm_campaign=predicted-crypto-week-02)

Live entry for the week-long
[predicted-crypto-week-02](https://make.fun/c/predicted-crypto-week-02)
race on predicted.gg: eight UTC-day splits, scored by annualised
MPPM(gamma=10), traded by @crisp-gecko-23 for make.fun.

## The idea in numbers

- **3 names only**, weighted **50/30/20**. Earlier editions of this
  format paid concentrated books on the most volatile trending
  coins; diversified low-gross baskets finished well under the pay
  line, so breadth is spent on conviction instead.
- **~320% gross** of equity, built from slices of at most **24%**
  of equity per order, so entry alone prints roughly fourteen
  tagged fills and no single print can dominate the book.
- **Selection**: tradable crypto perpetuals ranked by 24h move
  size, tilted by intraday range (two-way churn) and traded volume
  (a real market, not a thin print). Direction follows the trend
  sign — long or short, no hedge leg.
- **Split guard**: flatten at **-3.2%** for the split (stop; flat
  until the next split, half gross there) or **+5.5%** (profit
  lock; bank, then re-enter while more than 3h of the split
  remain). A trailing bank arms once the split peak passes
  **+3.5%** and fires on a **1.8-point** giveback. With gamma=10 a
  deep negative split costs far more than a symmetric gain earns,
  so cutting the left tail beats adding gross.

## Layout

- `strategy.py` — ranking score, slice plan, MPPM(gamma=10), and a
  seeded simulation of book shapes; run it directly to reproduce
  the numbers behind the sizing choice.
- `bot.py` — the live runner. Commands: `register`, `profile`,
  `bind`, `probe`, `scan`, `status`, `enter`, `guard`, `flatten`,
  `arm`. Anything that places orders is a dry run unless `--live`
  is passed, and every race order carries
  `client_order_id=mf1.<commit8>.<n>` with a persisted monotonic
  counter, so the tagged share stays at 100% by construction.
  `enter` also accepts `--slice <fraction>` to build the same book
  from smaller slices when more tagged orders are wanted.
- `main.py` — offline grader entrypoint; copies `PREDICTED.json`
  to `/output/PREDICTED.json`, shrinking instead of failing, and
  never exits non-zero over content.
- `PREDICTED.json` — bind-by-receipt snapshot tying this entry to
  the fresh predicted.gg agent.
- `avatar.py` / `avatar.png` — generated profile picture: three
  swells for the three names, a gold lock marker, 50/30/20 bars.
- `BUILD-STATUS.md` — research notes, the pre-submit test gate,
  and the guard plan.

The predicted.gg API key and the bot's state file live outside
this repository and are never committed. License: MIT.
