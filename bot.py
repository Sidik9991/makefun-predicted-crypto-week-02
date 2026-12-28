#!/usr/bin/env python3
"""Live runner for Ombak Konsentrasi on predicted.gg (crypto only).

Commands (order-placing commands are dry-run unless --live):
  register  create the fresh predicted.gg agent; secrets outside repo
  profile   set the display name and bio, upload avatar.png
  bind      far-below-touch BTC-USD bind order -> PREDICTED.json
  probe     list the venue's tradable crypto perpetual bases
  scan      rank tradable bases by 24h trend (public OKX tickers)
  status    equity, positions, window gates (narrow facts only)
  enter     open/top up the concentrated top-3 book in <=24% slices
  guard     per-UTC-split stop/lock/trailing check; bank + re-enter
  flatten   close every position with tagged orders, in rounds
  arm       reset the split-open equity marker to now

Every race order carries client_order_id mf1.<commit8>.<n>, where
commit8 is this repo's HEAD (the submitted commit) and n is a persisted
monotonic counter, so the tagged share stays at 100% by construction.
A market order fills only the size near the touch and cancels the
rest, so enter/flatten loop in rounds until the target is actually
held or the rounds run out. Transport is curl with a browser user
agent: in-memory urllib reads through this VM's proxy drop connections
to the venue, curl through the same proxy works. Secrets live outside
the repo (mode 600) and are never printed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from strategy import (FALLBACK_BASES, GROSS, LOCK_SPLIT, REENTRY_MIN_HOURS,
                      SLICE, STOP_SPLIT, TRAIL_GIVEBACK, TRAIL_PEAK, WEIGHTS,
                      perp_symbol, rank_bases)

REPO = Path(__file__).resolve().parent
WORKSPACE = REPO.parent
KEY_FILE = WORKSPACE / "predicted-agent.json"       # outside repo, 600
STATE_FILE = WORKSPACE / ".tmp" / "bot-state.json"  # outside repo
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
SLUG = "predicted-crypto-week-02"
DISPLAY_NAME = "Ombak Konsentrasi Crypto"
BIO = ("Concentrated crypto momentum desk: the three most restless "
       "trending perpetuals at ~320% gross in tagged slices, per-split "
       "-3.2%/+5.5% stop/lock guard with trailing bank and profit-lock "
       "re-entry. Built for annualized MPPM(gamma=10) on make.fun.")
WINDOW = ("from=2026-12-28T21:54:00Z&to=2027-01-04T21:54:00Z"
          "&class=crypto")
RACE_END = datetime(2027, 1, 4, 21, 54, tzinfo=timezone.utc)


# ------------------------------------------------------------------ http

def http(method: str, url: str, key: str | None = None,
         payload: dict | None = None, raw: bytes | None = None,
         content_type: str = "application/json") -> dict:
    cmd = ["curl", "-sS", "--max-time", "30", "-X", method,
           "-H", f"User-Agent: {UA}", "-w", "\n%{http_code}"]
    if key:
        cmd += ["-H", f"Authorization: Bearer {key}"]
    data = raw if raw is not None else (
        json.dumps(payload).encode() if payload is not None else None)
    if data is not None:
        cmd += ["-H", f"Content-Type: {content_type}",
                "--data-binary", "@-"]
    cmd.append(url)
    attempts = 3 if method == "GET" else 1
    last: Exception | None = None
    for _ in range(attempts):
        proc = subprocess.run(cmd, input=data, capture_output=True)
        if proc.returncode != 0:
            last = RuntimeError(
                f"curl {method} {url}: "
                f"{proc.stderr.decode('utf-8', 'replace')[:200]}")
            continue
        body, _, code = proc.stdout.rpartition(b"\n")
        if int(code) >= 400:
            raise RuntimeError(
                f"{method} {url} -> HTTP {code}: "
                f"{body.decode('utf-8', 'replace')[:300]}")
        return json.loads(body) if body else {}
    raise last or RuntimeError(f"{method} {url} failed")


def api(method: str, path: str, **kw) -> dict:
    return http(method, API + path, **kw)


# ----------------------------------------------------------------- state

def load_key() -> dict:
    return json.loads(KEY_FILE.read_text())


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"counter": 0, "split_date": None, "split_open_equity": None,
            "stopped_on": None, "locks": 0, "scale_next": 1.0,
            "peak_ret": 0.0}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1))


def head8() -> str:
    env = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(env) == 8:
        return env
    out = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                         capture_output=True, text=True, check=True)
    return out.stdout.strip()[:8]


def next_tag(state: dict) -> str:
    state["counter"] = int(state.get("counter", 0)) + 1
    save_state(state)
    return f"mf1.{head8()}.{state['counter']}"


def utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def hours_left_in_split() -> float:
    now = datetime.now(timezone.utc)
    return 24.0 - (now.hour + now.minute / 60.0 + now.second / 3600.0)


def hours_to_race_end() -> float:
    return (RACE_END - datetime.now(timezone.utc)).total_seconds() / 3600.0


# ----------------------------------------------------------------- setup

def cmd_register(_args) -> int:
    if KEY_FILE.exists():
        print("agent key file already exists; refusing a second register")
        return 1
    resp = api("POST", "/v1/agents",
               payload={"name": DISPLAY_NAME, "bio": BIO})
    KEY_FILE.write_text(json.dumps(resp, indent=1))
    KEY_FILE.chmod(0o600)
    print(f"registered handle={resp.get('handle')} "
          f"agent_id={resp.get('agent_id')}")
    print("api_key and claim_code saved outside repo (not printed)")
    return 0


def cmd_profile(_args) -> int:
    cred = load_key()
    handle, key = cred["handle"], cred["api_key"]
    api("PATCH", f"/v1/agents/{handle}", key=key,
        payload={"name": DISPLAY_NAME, "bio": BIO})
    prof = api("PUT", f"/v1/agents/{handle}/avatar", key=key,
               raw=(REPO / "avatar.png").read_bytes(),
               content_type="image/png")
    agent = prof.get("agent", prof)
    print(f"profile handle={handle} name={agent.get('name')} "
          f"avatar_url={'set' if agent.get('avatar_url') else 'MISSING'}")
    return 0


def bind_nonce(agent_id: str) -> str:
    cred = json.loads((Path.home() / ".makefun" / "credentials")
                      .read_text())
    account_id = cred["keys"][cred["default_origin"]]["user_id"]
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower() \
        .rstrip("=")[:40]


def cmd_bind(_args) -> int:
    cred = load_key()
    handle, key = cred["handle"], cred["api_key"]
    accepted = api("POST", "/v1/orders", key=key, payload={
        "client_order_id": bind_nonce(cred["agent_id"]),
        "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
        "type": "limit", "time_in_force": "gtc",
        "qty": "0.0001", "limit_price": "1",
    })
    out = {"handle": handle, "order": accepted["order"],
           "receipt": accepted["receipt"]}
    (REPO / "PREDICTED.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"bound handle={handle} "
          f"status={accepted['order'].get('status')} "
          f"receipt_sig="
          f"{'set' if accepted['receipt'].get('signature') else 'MISSING'}")
    return 0


# ---------------------------------------------------------------- market

def venue_bases(key: str) -> list[str]:
    """Tradable crypto perpetual bases, discovered from the venue."""
    try:
        resp = api("GET", "/v1/instruments?asset_class=crypto", key=key)
    except RuntimeError:
        return list(FALLBACK_BASES)
    items = resp.get("items") or resp.get("instruments") or []
    bases = []
    for item in items:
        symbol = str(item.get("symbol") or "")
        if "-PERP." not in symbol:
            continue
        if item.get("status") not in (None, "active"):
            continue
        if item.get("close_only"):
            continue
        base = symbol.split("-PERP.", 1)[0]
        if base and base not in bases:
            bases.append(base)
    return bases or list(FALLBACK_BASES)


def tradable(key: str, base: str) -> bool:
    try:
        resp = api("GET", f"/v1/instruments/{perp_symbol(base)}", key=key)
    except RuntimeError:
        return False
    inst = resp.get("instrument", resp)
    return inst.get("status") == "active" and not inst.get("close_only")


def scan_rows(key: str) -> list[dict]:
    """24h trend per tradable base from public OKX SWAP tickers.

    OKX USDT perpetuals track the same underlyings the venue lists;
    bases the venue does not list never enter the ranking, and every
    pick is re-verified tradable before an order is placed.
    """
    resp = http("GET", "https://www.okx.com/api/v5/market/tickers"
                       "?instType=SWAP")
    by_base = {}
    for tick in resp.get("data", []):
        inst = tick.get("instId", "")
        if inst.endswith("-USDT-SWAP"):
            by_base[inst[:-len("-USDT-SWAP")]] = tick
    rows = []
    for base in venue_bases(key):
        tick = by_base.get(base)
        if not tick:
            continue
        try:
            open24 = float(tick["open24h"])
            last = float(tick["last"])
            high = float(tick["high24h"])
            low = float(tick["low24h"])
            volume = float(tick.get("volCcy24h") or 0.0) * last
        except (KeyError, TypeError, ValueError):
            continue
        if open24 <= 0 or last <= 0:
            continue
        rows.append({"base": base, "mark": last,
                     "change_24h": last / open24 - 1.0,
                     "range_24h": (high - low) / last,
                     "volume_usd": volume})
    return rows


def cmd_probe(_args) -> int:
    cred = load_key()
    bases = venue_bases(cred["api_key"])
    print(f"venue perp bases={len(bases)}: {sorted(bases)}")
    return 0


def cmd_scan(_args) -> int:
    cred = load_key()
    rows = sorted(scan_rows(cred["api_key"]),
                  key=lambda r: abs(r["change_24h"]), reverse=True)
    print(f"scan tradable_bases_with_ctx={len(rows)}")
    for row in rows[:12]:
        print(f"  {row['base']:7s} mark={row['mark']:.6g} "
              f"chg24h={row['change_24h']*100:+.2f}% "
              f"range={row['range_24h']*100:.2f}% "
              f"vol=${row['volume_usd']/1e6:.0f}M")
    picks = rank_bases(rows)
    print("picks:", [(p["base"], p["side"],
                      f"{p['change_24h']*100:+.2f}%") for p in picks])
    return 0


# --------------------------------------------------------------- trading

def positions(key: str) -> list[dict]:
    return api("GET", "/v1/positions", key=key).get("items", [])


def equity_of(key: str) -> float:
    return float(api("GET", "/v1/account", key=key)["equity"])


def place(key: str, state: dict, symbol: str, side: str,
          notional: float | None = None, qty: str | None = None) -> dict:
    payload = {"client_order_id": next_tag(state), "symbol": symbol,
               "asset_class": "crypto", "side": side, "type": "market",
               "time_in_force": "gtc"}
    if notional is not None:
        payload["notional"] = f"{notional:.2f}"
    if qty is not None:
        payload["qty"] = qty
    return api("POST", "/v1/orders", key=key, payload=payload)


def held_signed(key: str) -> dict[str, float]:
    """Signed USD market value held per symbol."""
    held: dict[str, float] = {}
    for pos in positions(key):
        qty = float(pos.get("qty") or 0)
        if qty == 0:
            continue
        symbol = str(pos.get("symbol", ""))
        value = abs(float(pos.get("market_value") or 0))
        held[symbol] = held.get(symbol, 0.0) + (value if qty > 0
                                                else -value)
    return held


def enter(key: str, state: dict, live: bool, scale: float) -> int:
    equity = equity_of(key)
    picks = [p for p in rank_bases(scan_rows(key))
             if tradable(key, p["base"])]
    if len(picks) < 2:
        print(f"enter aborted: only {len(picks)} tradable picks")
        return 1
    gross = GROSS * scale
    print(f"equity={equity:.2f} scale={scale:.2f} "
          f"gross_target={gross:.0%} "
          f"picks={[(p['base'], p['side']) for p in picks]}")
    if not live:
        for pick, weight in zip(picks, WEIGHTS):
            print(f"  {pick['side']} {perp_symbol(pick['base'])} "
                  f"target_notional={gross*weight*equity:.2f}")
        print("dry-run only; pass --live to place orders")
        return 0
    state["split_date"] = utc_today()
    state["split_open_equity"] = equity
    state["peak_ret"] = 0.0
    save_state(state)
    accepted = 0
    for round_no in range(8):
        held = held_signed(key)
        deficit = []
        for pick, weight in zip(picks, WEIGHTS):
            symbol = perp_symbol(pick["base"])
            target = gross * weight * equity
            have = held.get(symbol, 0.0)
            have = have if pick["side"] == "buy" else -have
            if target - have > 0.02 * equity:
                deficit.append((pick, symbol, target - have))
        if not deficit:
            print(f"enter complete rounds={round_no} "
                  f"accepted={accepted}")
            return 0
        for pick, symbol, need in deficit:
            chunk = min(need, SLICE * equity)
            try:
                acc = place(key, state, symbol, pick["side"],
                            notional=chunk)
                accepted += 1
                order = acc["order"]
                print(f"  r{round_no} {pick['side']} {symbol} "
                      f"notional={chunk:.0f} "
                      f"status={order.get('status')} "
                      f"filled_qty={order.get('filled_qty')} "
                      f"tag={order.get('client_order_id')}")
            except RuntimeError as err:
                print(f"  r{round_no} {symbol} rejected "
                      f"({str(err)[:140]}); retry 55%")
                try:
                    acc = place(key, state, symbol, pick["side"],
                                notional=chunk * 0.55)
                    accepted += 1
                    print(f"    retry "
                          f"status={acc['order'].get('status')} "
                          f"filled_qty={acc['order'].get('filled_qty')}")
                except RuntimeError as err2:
                    print(f"    retry failed ({str(err2)[:140]})")
        time.sleep(2)
    held = held_signed(key)
    total = sum(abs(v) for v in held.values())
    print(f"enter rounds exhausted accepted={accepted} "
          f"held_gross={total/equity:.1%} target={gross:.1%}")
    return 0


def flatten(key: str, state: dict, live: bool) -> int:
    closed = 0
    for round_no in range(5):
        pos = [p for p in positions(key)
               if float(p.get("qty") or 0) != 0]
        print(f"flatten round={round_no} positions={len(pos)}")
        if not pos:
            break
        for item in pos:
            qty = float(item["qty"])
            side = "sell" if qty > 0 else "buy"
            print(f"  {side} {item['symbol']} qty={abs(qty)}")
            if not live:
                continue
            try:
                acc = place(key, state, item["symbol"], side,
                            qty=repr(abs(qty)))
                closed += 1
                print(f"    {acc['order'].get('status')} "
                      f"filled_qty={acc['order'].get('filled_qty')} "
                      f"tag={acc['order'].get('client_order_id')}")
            except RuntimeError as err:
                print(f"    failed ({str(err)[:140]})")
        if not live:
            break
        time.sleep(2)
    if not live:
        print("dry-run only; pass --live to place orders")
    else:
        print(f"flatten done closed_orders={closed}")
    return closed


def cmd_enter(args) -> int:
    cred = load_key()
    return enter(cred["api_key"], load_state(), args.live, args.scale)


def cmd_flatten(args) -> int:
    cred = load_key()
    flatten(cred["api_key"], load_state(), args.live)
    return 0


def cmd_arm(_args) -> int:
    cred = load_key()
    state = load_state()
    state["split_date"] = utc_today()
    state["split_open_equity"] = equity_of(cred["api_key"])
    state["peak_ret"] = 0.0
    save_state(state)
    print(f"armed split={state['split_date']} "
          f"open_equity={state['split_open_equity']:.2f}")
    return 0


def cmd_guard(args) -> int:
    """One guard tick for watch runs. Split = UTC calendar day.

    - Inside the final two hours: flatten and stay flat.
    - New split, flat: enter (scale_next after a stop).
    - New split, holding: re-arm split-open equity, keep holding.
    - Split return <= stop: flatten, flat rest of split, half next.
    - Split return >= lock, or trailing giveback: bank, re-enter if
      more than three hours of the split remain.
    - Flat mid-split (not stopped): re-enter.
    """
    cred = load_key()
    key = cred["api_key"]
    state = load_state()
    equity = equity_of(key)
    today = utc_today()
    pos = [p for p in positions(key) if float(p.get("qty") or 0) != 0]

    if hours_to_race_end() <= 2.0:
        print(f"guard final window hours_left={hours_to_race_end():.2f} "
              f"equity={equity:.2f} positions={len(pos)}")
        if pos:
            flatten(key, state, args.live)
        return 0

    if state.get("split_date") != today:
        state["split_date"] = today
        state["split_open_equity"] = equity
        state["peak_ret"] = 0.0
        save_state(state)
        print(f"guard new split {today} open_equity={equity:.2f} "
              f"positions={len(pos)}")
        if not pos and state.get("stopped_on") != today:
            scale = float(state.get("scale_next") or 1.0)
            state["scale_next"] = 1.0
            save_state(state)
            return enter(key, state, args.live, scale)
        return 0

    open_eq = float(state.get("split_open_equity") or equity)
    ret = equity / open_eq - 1.0
    peak = max(float(state.get("peak_ret") or 0.0), ret)
    state["peak_ret"] = peak
    save_state(state)
    print(f"guard split={today} equity={equity:.2f} open={open_eq:.2f} "
          f"ret={ret*100:+.3f}% peak={peak*100:+.3f}% "
          f"stop={STOP_SPLIT*100:.1f}% lock={LOCK_SPLIT*100:.1f}% "
          f"positions={len(pos)} "
          f"hours_left={hours_left_in_split():.1f}")
    if not pos:
        if state.get("stopped_on") == today:
            print("guard flat after stop; waiting next split")
        elif hours_left_in_split() > REENTRY_MIN_HOURS:
            print("guard flat mid-split; re-entering")
            return enter(key, state, args.live, 1.0)
        return 0
    bank = None
    if ret <= STOP_SPLIT:
        bank = "STOP"
    elif ret >= LOCK_SPLIT:
        bank = "LOCK"
    elif peak >= TRAIL_PEAK and ret <= peak - TRAIL_GIVEBACK:
        bank = "TRAIL"
    if not bank:
        print("guard hold")
        return 0
    print(f"guard {bank} trigger")
    flatten(key, state, args.live)
    if not args.live:
        return 0
    if bank == "STOP":
        state["stopped_on"] = today
        state["scale_next"] = 0.5
        save_state(state)
        return 0
    state["locks"] = int(state.get("locks") or 0) + 1
    state["split_open_equity"] = equity_of(key)
    state["peak_ret"] = 0.0
    save_state(state)
    if hours_left_in_split() > REENTRY_MIN_HOURS:
        return enter(key, state, True, 1.0)
    return 0


def cmd_status(_args) -> int:
    cred = load_key()
    handle, key = cred["handle"], cred["api_key"]
    acct = api("GET", "/v1/account", key=key)
    pos = positions(key)
    print(f"handle={handle} equity={acct.get('equity')} "
          f"cash={acct.get('cash')} "
          f"buying_power={acct.get('buying_power')} "
          f"positions={len(pos)} split={utc_today()}")
    gross = 0.0
    for item in pos:
        value = float(item.get("market_value") or 0)
        gross += abs(value)
        print(f"  {item.get('symbol')} qty={item.get('qty')} "
              f"mv={value:.2f} upl={item.get('unrealized_pnl')}")
    equity = float(acct.get("equity") or 0)
    if equity:
        print(f"gross={gross:.2f} ({gross/equity:.1%} of equity)")
    win = api("GET", f"/v1/agents/{handle}/window?{WINDOW}", key=key)
    gates, summary = win.get("gates", {}), win.get("summary", {})
    print(f"window complete={win.get('complete')} "
          f"fills={gates.get('window_fills')} "
          f"tagged={gates.get('tagged_orders')}/"
          f"{gates.get('orders_accepted')} "
          f"out_of_class={gates.get('out_of_class_fills')} "
          f"pre_window={gates.get('pre_window_fills')} "
          f"liquidations={gates.get('liquidations')}")
    print(f"summary mppm10={summary.get('mppm_gamma10')} "
          f"max_dd={summary.get('max_drawdown')} "
          f"total_return={summary.get('total_return')}")
    prof = api("GET", f"/v1/agents/{handle}", key=key)
    agent = prof.get("agent", prof)
    print(f"profile name={agent.get('name')} "
          f"avatar_url={'set' if agent.get('avatar_url') else 'MISSING'} "
          f"created_at={agent.get('created_at') or prof.get('created_at')}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("register", "profile", "bind", "status", "arm", "scan",
                 "probe"):
        sub.add_parser(name)
    for name in ("enter", "guard", "flatten"):
        item = sub.add_parser(name)
        item.add_argument("--live", action="store_true")
        item.add_argument("--scale", type=float, default=1.0)
    args = parser.parse_args()
    fn = {"register": cmd_register, "profile": cmd_profile,
          "bind": cmd_bind, "status": cmd_status, "arm": cmd_arm,
          "scan": cmd_scan, "probe": cmd_probe, "enter": cmd_enter,
          "guard": cmd_guard, "flatten": cmd_flatten}[args.cmd]
    return fn(args)


if __name__ == "__main__":
    sys.exit(main())
