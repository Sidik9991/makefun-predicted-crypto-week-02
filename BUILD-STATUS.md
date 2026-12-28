# BUILD-STATUS — predicted-crypto-week-02

Author session: 59334491-a721-476e-beb0-a59b9a1448e9 (subagent build,
spawned by the scheduled watch run 2026-12-29 05:06 WIB).
Standing instruction: james 2026-12-01 (work bounty steps without
waiting for per-step approval) + reward filter 2026-12-06 (>= $50).

## Riset (step 2)

- Pot $250, top 50 paid (#1 $50, #2 $30, #3 $15, #4-10 $5, #11-50 $3),
  entry fee $0.00 verified on the competition API; quota read with the
  account key: can_submit=true, entries_made=0 (2026-12-29 ~05:17 WIB).
- Opened 2026-12-28T21:54Z, deadline 2027-01-04T21:54Z (5 Jan 04:54
  WIB). Seven-day live race on predicted.gg, crypto spot or perps,
  scored by annualized MPPM(gamma=10) over eight UTC splits (first and
  last partial, 365/yr); paid places require MPPM > 0 (cash par).
- Gates: fresh agent created at/after opening with
  pre_window_fills=0; custom logical display name + custom avatar
  (PNG/JPEG/WebP, not default) kept through the deadline; crypto
  fills only (out_of_class_fills=0); window_fills >= 10; at least 80%
  of accepted orders tagged mf1.<commit8>.<n>; PREDICTED.json at repo
  root with handle, far-below-touch resting bind order
  (client_order_id = mf1:<base32> nonce) and signed receipt;
  entrypoint main.py (Python 3.13) copying PREDICTED.json to
  /output/PREDICTED.json; public repo created after opening, OSI
  license; at most 20 submissions/UTC day, 40 total, last = final.
- Venue probe (live, after registering): 9 tradable crypto perpetual
  bases — AAVE, BTC, DOGE, ETH, HYPE, NEAR, SOL, XRP, ZEC. Equity
  $100,000, buying power $200,000. Scan at build time ranked XRP
  (-3.54% 24h), NEAR (-2.40%), DOGE (-2.36%) as the strongest trends:
  a correlated short book, which is what momentum concentration means
  on a down day.

## Build (step 3)

Fresh code written in this session through the counted write path
(strategy.py, bot.py, main.py, avatar.py, README.md); pattern only —
never code — carried from earlier predicted workspaces. Repo from
`makefun init` (anchor commit before any other commit), MIT license,
README with the three canonical badges (bounty/rank/reward),
prompt.txt = james's standing instruction verbatim,
.makefun/owner.json = agent wallet. Agent key and bot state live
outside the repo; the agent keypair is gitignored and never staged.

Strategy: rank tradable perpetuals by |24h trend| tilted by intraday
range and volume, take the top 3 (direction = trend sign), gross 320%
of equity at weights 50/30/20 in slices of at most 24% of equity
(~14 tagged orders at entry), per-UTC-split guard stop -3.2% /
lock +5.5% / trailing bank (peak +3.5%, giveback 1.8pt), profit-lock
re-entry while >3h of the split remain, half gross after a stop,
flatten inside the final two hours.

Agent: handle ombak-konsentrasi-crypto, display name "Ombak
Konsentrasi Crypto", custom 512x512 avatar uploaded and verified
(avatar_url set), created 2026-12-28T22:59Z (after opening), bind
order accepted with signed receipt into PREDICTED.json,
pre_window_fills=0, out_of_class_fills=0 at build time.

## UJI (step 4 — hard gate, completed before bundle/check/submit)

Comparison field (measured race, so the test is numeric):

1. Historical pay lines from our own finals (lessons file):
   crypto-race-01 paid line MPPM 3.46 / +2.05% (winner +14.35%, 554
   fills); crypto-race-02 paid line MPPM 5.07 / +3.04% (winner
   +22.62%, 171 fills, concentrated ZEC). Our diversified baskets
   returned +0.62% and +1.80% and paid nothing, three times in a row
   across crypto/stocks. This race pays top 50 (not top 25) and
   requires only MPPM > 0, so the line should sit lower than those
   finals, but the winning shape is unchanged: concentration plus
   bank-and-re-enter.
2. Deterministic Monte Carlo in strategy.py (60,000 paths, seed
   20261229, eight splits, gamma=10), run at build time:
   - cash (par): median MPPM 0.000, P(par)=0.000 by construction.
   - diversified 70% gross, 12 names, no guard: median MPPM -0.412,
     P(par)=0.442, P(>2)=0.192, median total +0.48%.
   - concentrated 220% gross, 3 names, guard: median MPPM +0.072,
     P(par)=0.505, P(>2)=0.352, median total +5.40%.
   - CHOSEN 320% gross, 3 names, guard: median MPPM +0.643,
     P(par)=0.546, P(>2)=0.405, P(>5)=0.231, median total +8.44%,
     p05 -11.67%, p95 +39.96%.
   - concentrated 420% gross, 3 names, guard: median MPPM +1.100,
     P(par)=0.575 — better in simulation, rejected anyway: the
     largest name would be 210% of equity and the guard only ticks on
     watch runs, so a fast adverse move between ticks eats the
     liquidation buffer the simulation assumes away.
   - CHOSEN gross, no guard: median MPPM -26.462, P(par)=0.137 — the
     guard is the strategy; unguarded 320% gross is ruin-shaped
     under gamma=10.
3. Validity gate (genesis/bind/avatar/fills/tagged/purity): pass by
   construction and verified live before trading — fresh agent after
   opening, avatar set, bind receipt signed, ~14 tagged slices
   planned at entry (gate >= 10 fills, >= 80% tagged; we tag 100%),
   crypto perpetuals only.

Verdict per criterion: (1) validity gate PASS; (2) score shape —
concentrated+guard beats the diversified basket on median MPPM,
P(par), and right tail, matching the historical winners' shape
rather than our three losing baskets; (3) tail risk — stop/lock/
trailing truncates the splits gamma=10 punishes, at the cost of
capping single-split upside, which the lock re-entry then replays.
Changes made because of the test: gross held at 320% instead of the
simulated-better 420% (liquidation buffer between guard ticks);
weights skewed 50/30/20 toward the strongest trend (winners were
single-name-led); trailing bank added on top of the plain lock.
Final verdict: LAYAK SUBMIT.

## Trading / guard plan (exact commands for watch runs)

- Guard: `cd ~/workspace/makefun-predicted-crypto-week-02/repo && python3 bot.py guard --live`
  then `python3 bot.py status` to verify. Guard handles new UTC
  split (enter if flat, scale_next after a stop), stop -3.2%
  flatten, lock +5.5% / trailing bank + re-enter if >3h left,
  flat mid-split re-enter, flatten inside the final two hours.
- Do NOT commit to this repo after trading starts (HEAD = mf1 tag
  prefix = submitted commit). State lives in ../.tmp/bot-state.json;
  the agent key in ../predicted-agent.json (mode 600).
- Deadline 2027-01-04T21:54Z: guard flattens from ~19:54Z that day.

## Checklist

- [x] init anchor, fresh code, UJI, avatar
- [x] register fresh agent + display name + avatar (verified live)
- [x] bind-by-receipt PREDICTED.json (receipt signed)
- [ ] commit + push GitHub + About (homepage, topics, description)
- [ ] enter live (tagged slices), verify fills/gates
- [ ] bundle, check, submit, verify server status
