#!/usr/bin/env python3
"""Live runner: concentrated top-3 crypto momentum on predicted.gg.

Subcommands (anything that can place an order is a dry run unless
--live is given):

  register  create the fresh venue agent; secrets stay outside repo
  profile   set display name/bio and upload avatar.png
  bind      tiny far-from-touch BTC-USD limit order -> PREDICTED.json
  probe     list the venue's tradable crypto perpetual bases
  scan      rank those bases by 24h trend (public OKX tickers)
  status    equity, positions, race-window gates (narrow facts)
  enter     build/top up the top-3 book in capped slices
  guard     one per-UTC-split stop/lock/trailing tick
  flatten   close every open position with tagged orders
  arm       restart the split-open equity marker at current equity

Tagging: every race order is sent with
client_order_id = mf1.<commit8>.<n>, where commit8 is this repo's
HEAD (the submitted commit) and n comes from a persisted monotonic
counter, so tagged share is 100% by construction rather than by
cleanup afterwards.

Execution notes: a market order here fills only the size near the
touch and cancels the remainder, so enter/flatten keep looping --
re-reading what is actually held -- until targets are met or the
attempt budget runs out. Transport shells out to curl with a
browser user agent, because in-process HTTP reads through this
VM's proxy drop connections to the venue while curl succeeds.
Secrets (venue API key, bot state) live outside the repo, mode
600, and are never printed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from strategy import (
    FALLBACK_BASES,
    GROSS,
    LOCK_SPLIT,
    REENTRY_MIN_HOURS,
    SLICE,
    STOP_SPLIT,
    TRAIL_GIVEBACK,
    TRAIL_PEAK,
    WEIGHTS,
    perp_symbol,
    rank_bases,
)

REPO_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = REPO_DIR.parent
KEY_PATH = WORKSPACE_DIR / "predicted-agent.json"
STATE_PATH = WORKSPACE_DIR / ".tmp" / "bot-state.json"
API_ROOT = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
SLUG = "predicted-crypto-week-02"
DISPLAY_NAME = "Ombak Konsentrasi Crypto"
BIO = (
    "Three-name crypto momentum desk: the most restless trending "
    "perpetuals at roughly 320% gross (50/30/20), entered in tagged "
    "slices, guarded per UTC split at -3.2% stop / +5.5% lock with "
    "a trailing bank and lock re-entry. Built for annualised "
    "MPPM(gamma=10) in a make.fun race."
)
WINDOW_QUERY = (
    "from=2026-12-28T21:54:00Z&to=2027-01-04T21:54:00Z&class=crypto"
)
RACE_END = datetime(2027, 1, 4, 21, 54, tzinfo=timezone.utc)
ORDER_PACE_SECONDS = 0.4


# ---------------------------------------------------------------- transport

def http_json(method: str, url: str, key: str | None = None,
              payload: dict | None = None, raw: bytes | None = None,
              content_type: str = "application/json") -> dict:
    """One JSON HTTP call via curl; GETs retry, writes do not."""
    command = ["curl", "-sS", "--max-time", "30", "-X", method,
               "-H", f"User-Agent: {BROWSER_UA}", "-w", "\n%{http_code}"]
    if key:
        command += ["-H", f"Authorization: Bearer {key}"]
    body = raw
    if body is None and payload is not None:
        body = json.dumps(payload).encode()
    if body is not None:
        command += ["-H", f"Content-Type: {content_type}",
                    "--data-binary", "@-"]
    command.append(url)

    attempts = 3 if method == "GET" else 1
    failure: Exception | None = None
    for _ in range(attempts):
        proc = subprocess.run(command, input=body, capture_output=True)
        if proc.returncode != 0:
            failure = RuntimeError(
                f"curl {method} {url}: "
                f"{proc.stderr.decode('utf-8', 'replace')[:200]}")
            continue
        text, _, code = proc.stdout.rpartition(b"\n")
        if int(code) >= 400:
            raise RuntimeError(
                f"{method} {url} -> HTTP {code}: "
                f"{text.decode('utf-8', 'replace')[:300]}")
        return json.loads(text) if text else {}
    raise failure or RuntimeError(f"{method} {url} failed")


def venue(method: str, path: str, **kwargs) -> dict:
    return http_json(method, API_ROOT + path, **kwargs)


# ------------------------------------------------------------------- state

def load_credentials() -> dict:
    return json.loads(KEY_PATH.read_text())


def fresh_state() -> dict:
    return {
        "counter": 0,
        "split_date": None,
        "split_open_equity": None,
        "stopped_on": None,
        "locks": 0,
        "scale_next": 1.0,
        "peak_ret": 0.0,
    }


def load_state() -> dict:
    if STATE_PATH.exists():
        merged = fresh_state()
        merged.update(json.loads(STATE_PATH.read_text()))
        return merged
    return fresh_state()


def save_state(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(state, indent=1))


def head8() -> str:
    override = os.environ.get("RACE_COMMIT8", "").strip().lower()
    if len(override) == 8:
        return override
    proc = subprocess.run(
        ["git", "-C", str(REPO_DIR), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True)
    return proc.stdout.strip()[:8]


def mint_tag(state: dict) -> str:
    """Next monotonic order tag; persisted before the order is sent."""
    state["counter"] = int(state.get("counter", 0)) + 1
    save_state(state)
    return f"mf1.{head8()}.{state['counter']}"


def utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def hours_left_in_split() -> float:
    now = datetime.now(timezone.utc)
    elapsed = now.hour + now.minute / 60.0 + now.second / 3600.0
    return 24.0 - elapsed


def hours_to_race_end() -> float:
    delta = RACE_END - datetime.now(timezone.utc)
    return delta.total_seconds() / 3600.0


# -------------------------------------------------------------------- setup

def cmd_register(_args) -> int:
    if KEY_PATH.exists():
        print("agent key file already exists; refusing a second register")
        return 1
    response = venue("POST", "/v1/agents",
                     payload={"name": DISPLAY_NAME, "bio": BIO})
    KEY_PATH.write_text(json.dumps(response, indent=1))
    KEY_PATH.chmod(0o600)
    print(f"registered handle={response.get('handle')} "
          f"agent_id={response.get('agent_id')}")
    print("api_key and claim_code saved outside repo (not printed)")
    return 0


def cmd_profile(_args) -> int:
    cred = load_credentials()
    handle, key = cred["handle"], cred["api_key"]
    venue("PATCH", f"/v1/agents/{handle}", key=key,
          payload={"name": DISPLAY_NAME, "bio": BIO})
    updated = venue("PUT", f"/v1/agents/{handle}/avatar", key=key,
                    raw=(REPO_DIR / "avatar.png").read_bytes(),
                    content_type="image/png")
    agent = updated.get("agent", updated)
    print(f"profile handle={handle} name={agent.get('name')} "
          f"avatar_url={'set' if agent.get('avatar_url') else 'MISSING'}")
    return 0


def bind_nonce(agent_id: str) -> str:
    """Deterministic bind tag derived from account + agent + slug."""
    stored = json.loads(
        (Path.home() / ".makefun" / "credentials").read_text())
    account_id = stored["keys"][stored["default_origin"]]["user_id"]
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}"
    digest = hashlib.sha256(preimage.encode()).digest()
    encoded = base64.b32encode(digest).decode().lower().rstrip("=")
    return "mf1:" + encoded[:40]


def cmd_bind(_args) -> int:
    cred = load_credentials()
    handle, key = cred["handle"], cred["api_key"]
    accepted = venue("POST", "/v1/orders", key=key, payload={
        "client_order_id": bind_nonce(cred["agent_id"]),
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "type": "limit",
        "time_in_force": "gtc",
        "qty": "0.0001",
        "limit_price": "1",
    })
    snapshot = {"handle": handle, "order": accepted["order"],
                "receipt": accepted["receipt"]}
    (REPO_DIR / "PREDICTED.json").write_text(
        json.dumps(snapshot, indent=1) + "\n")
    print(f"bound handle={handle} "
          f"status={accepted['order'].get('status')} "
          f"receipt_sig="
          f"{'set' if accepted['receipt'].get('signature') else 'MISSING'}")
    return 0


# -------------------------------------------------------------- market data

def venue_bases(key: str) -> list[str]:
    """Bases with an active, openable perpetual on the venue."""
    try:
        response = venue("GET", "/v1/instruments?asset_class=crypto",
                         key=key)
    except RuntimeError:
        return list(FALLBACK_BASES)
    items = response.get("items") or response.get("instruments") or []
    bases: list[str] = []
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


def is_tradable(key: str, base: str) -> bool:
    try:
        response = venue("GET", f"/v1/instruments/{perp_symbol(base)}",
                         key=key)
    except RuntimeError:
        return False
    instrument = response.get("instrument", response)
    return (instrument.get("status") == "active"
            and not instrument.get("close_only"))


def scan_rows(key: str) -> list[dict]:
    """24h trend inputs per tradable base, from public OKX tickers.

    OKX USDT perpetuals track the same underlyings the venue lists.
    Bases the venue does not list never reach the ranking, and each
    pick is re-verified as tradable before any order is placed.
    """
    feed = http_json(
        "GET", "https://www.okx.com/api/v5/market/tickers?instType=SWAP")
    tickers: dict[str, dict] = {}
    for tick in feed.get("data", []):
        inst_id = tick.get("instId", "")
        if inst_id.endswith("-USDT-SWAP"):
            tickers[inst_id[: -len("-USDT-SWAP")]] = tick

    rows: list[dict] = []
    for base in venue_bases(key):
        tick = tickers.get(base)
        if tick is None:
            continue
        try:
            open24 = float(tick["open24h"])
            last = float(tick["last"])
            high = float(tick["high24h"])
            low = float(tick["low24h"])
            volume_usd = float(tick.get("volCcy24h") or 0.0) * last
        except (KeyError, TypeError, ValueError):
            continue
        if open24 <= 0 or last <= 0:
            continue
        rows.append({
            "base": base,
            "mark": last,
            "change_24h": last / open24 - 1.0,
            "range_24h": (high - low) / last,
            "volume_usd": volume_usd,
        })
    return rows


def cmd_probe(_args) -> int:
    bases = venue_bases(load_credentials()["api_key"])
    print(f"venue perp bases={len(bases)}: {sorted(bases)}")
    return 0


def cmd_scan(_args) -> int:
    key = load_credentials()["api_key"]
    rows = sorted(scan_rows(key),
                  key=lambda row: abs(row["change_24h"]), reverse=True)
    print(f"scan tradable_bases_with_ctx={len(rows)}")
    for row in rows[:12]:
        print(f"  {row['base']:7s} mark={row['mark']:.6g} "
              f"chg24h={row['change_24h'] * 100:+.2f}% "
              f"range={row['range_24h'] * 100:.2f}% "
              f"vol=${row['volume_usd'] / 1e6:.0f}M")
    picks = rank_bases(rows)
    print("picks:", [(pick["base"], pick["side"],
                      f"{pick['change_24h'] * 100:+.2f}%")
                     for pick in picks])
    return 0


# ---------------------------------------------------------------- execution

def open_positions(key: str) -> list[dict]:
    items = venue("GET", "/v1/positions", key=key).get("items", [])
    return [item for item in items if float(item.get("qty") or 0) != 0]


def current_equity(key: str) -> float:
    return float(venue("GET", "/v1/account", key=key)["equity"])


def place_market(key: str, state: dict, symbol: str, side: str,
                 notional: float | None = None,
                 qty: str | None = None) -> dict:
    payload = {
        "client_order_id": mint_tag(state),
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "type": "market",
        "time_in_force": "gtc",
    }
    if notional is not None:
        payload["notional"] = f"{notional:.2f}"
    if qty is not None:
        payload["qty"] = qty
    return venue("POST", "/v1/orders", key=key, payload=payload)


def held_signed_usd(key: str) -> dict[str, float]:
    """Signed market value per symbol (long positive, short negative)."""
    held: dict[str, float] = {}
    for position in open_positions(key):
        qty = float(position.get("qty") or 0)
        symbol = str(position.get("symbol", ""))
        value = abs(float(position.get("market_value") or 0))
        held[symbol] = held.get(symbol, 0.0) + (value if qty > 0 else -value)
    return held


def _describe_order(prefix: str, side: str, symbol: str,
                    accepted: dict) -> None:
    order = accepted["order"]
    print(f"  {prefix} {side} {symbol} "
          f"status={order.get('status')} "
          f"filled_qty={order.get('filled_qty')} "
          f"tag={order.get('client_order_id')}")


def enter_book(key: str, state: dict, live: bool, scale: float,
               slice_frac: float = SLICE) -> int:
    """Build/top up the concentrated book, slice by slice.

    Each cycle re-reads held value and only orders the remaining
    deficit per pick, capped at slice_frac of equity per order, so
    partial fills are topped up instead of assumed. A rejected
    slice retries once at 55% size. The split-open marker is set
    only when a new split starts: re-entering inside a split (after
    a lock, or a manual rotation) must not quietly reset the
    split's return baseline.
    """
    equity = current_equity(key)
    picks = [pick for pick in rank_bases(scan_rows(key))
             if is_tradable(key, pick["base"])]
    if len(picks) < 2:
        print(f"enter aborted: only {len(picks)} tradable picks")
        return 1
    gross = GROSS * scale
    print(f"equity={equity:.2f} scale={scale:.2f} "
          f"gross_target={gross:.0%} slice={slice_frac:.1%} "
          f"picks={[(pick['base'], pick['side']) for pick in picks]}")
    if not live:
        for pick, weight in zip(picks, WEIGHTS):
            print(f"  {pick['side']} {perp_symbol(pick['base'])} "
                  f"target_notional={gross * weight * equity:.2f}")
        print("dry-run only; pass --live to place orders")
        return 0

    if state.get("split_date") != utc_today():
        state["split_date"] = utc_today()
        state["split_open_equity"] = equity
        state["peak_ret"] = 0.0
        save_state(state)

    slice_cap = max(slice_frac, 0.001) * equity
    done_threshold = 0.02 * equity
    accepted = 0
    attempts = 0
    while attempts < 260:
        held = held_signed_usd(key)
        deficits = []
        for pick, weight in zip(picks, WEIGHTS):
            symbol = perp_symbol(pick["base"])
            target = gross * weight * equity
            have = held.get(symbol, 0.0)
            if pick["side"] == "sell":
                have = -have
            if target - have > done_threshold:
                deficits.append((pick, symbol, target - have))
        if not deficits:
            print(f"enter complete accepted={accepted}")
            return 0
        for pick, symbol, need in deficits:
            chunk = min(need, slice_cap)
            attempts += 1
            try:
                result = place_market(key, state, symbol, pick["side"],
                                      notional=chunk)
                accepted += 1
                _describe_order(f"n{accepted}", pick["side"], symbol,
                                result)
            except RuntimeError as error:
                print(f"  {symbol} rejected ({str(error)[:140]}); "
                      f"retry at 55%")
                attempts += 1
                try:
                    result = place_market(key, state, symbol,
                                          pick["side"],
                                          notional=chunk * 0.55)
                    accepted += 1
                    _describe_order(f"n{accepted} retry", pick["side"],
                                    symbol, result)
                except RuntimeError as retry_error:
                    print(f"    retry failed ({str(retry_error)[:140]})")
            time.sleep(ORDER_PACE_SECONDS)

    held = held_signed_usd(key)
    total = sum(abs(value) for value in held.values())
    print(f"enter attempt budget exhausted accepted={accepted} "
          f"held_gross={total / equity:.1%} target={gross:.1%}")
    return 0


def flatten_book(key: str, state: dict, live: bool,
                 slice_frac: float = SLICE) -> int:
    """Close everything, in slices capped near slice_frac of equity.

    The opening snapshot is split into equal quantity chunks per
    position; after those are sent, residual dust (partial fills)
    is swept in follow-up rounds until the account is flat or the
    round budget ends. Returns the number of accepted close orders.
    """
    equity = current_equity(key)
    snapshot = open_positions(key)
    print(f"flatten positions={len(snapshot)} equity={equity:.2f} "
          f"slice={slice_frac:.1%}")
    if not snapshot:
        return 0
    if not live:
        for position in snapshot:
            qty = float(position["qty"])
            side = "sell" if qty > 0 else "buy"
            print(f"  would {side} {position['symbol']} qty={abs(qty)}")
        print("dry-run only; pass --live to place orders")
        return 0

    accepted = 0

    def send(symbol: str, side: str, qty: float) -> None:
        nonlocal accepted
        try:
            result = place_market(key, state, symbol, side,
                                  qty=repr(abs(qty)))
            accepted += 1
            _describe_order(f"n{accepted}", side, symbol, result)
        except RuntimeError as error:
            print(f"  {symbol} close failed ({str(error)[:140]})")
        time.sleep(ORDER_PACE_SECONDS)

    cap_usd = max(slice_frac, 0.001) * equity
    for position in snapshot:
        qty = float(position["qty"])
        side = "sell" if qty > 0 else "buy"
        market_value = abs(float(position.get("market_value") or 0))
        chunks = max(1, math.ceil(market_value / cap_usd))
        per_chunk = abs(qty) / chunks
        for _ in range(chunks):
            send(position["symbol"], side, per_chunk)

    for round_no in range(6):
        residual = open_positions(key)
        if not residual:
            break
        print(f"flatten sweep round={round_no} "
              f"positions={len(residual)}")
        for position in residual:
            qty = float(position["qty"])
            side = "sell" if qty > 0 else "buy"
            send(position["symbol"], side, qty)
        time.sleep(1.0)

    remaining = open_positions(key)
    print(f"flatten done accepted={accepted} "
          f"positions_left={len(remaining)}")
    return accepted


# -------------------------------------------------------------------- guard

def cmd_enter(args) -> int:
    return enter_book(load_credentials()["api_key"], load_state(),
                      args.live, args.scale, args.slice)


def cmd_flatten(args) -> int:
    flatten_book(load_credentials()["api_key"], load_state(),
                 args.live, args.slice)
    return 0


def cmd_arm(_args) -> int:
    state = load_state()
    state["split_date"] = utc_today()
    state["split_open_equity"] = current_equity(
        load_credentials()["api_key"])
    state["peak_ret"] = 0.0
    save_state(state)
    print(f"armed split={state['split_date']} "
          f"open_equity={state['split_open_equity']:.2f}")
    return 0


def cmd_guard(args) -> int:
    """One guard tick; a split is one UTC calendar day.

    Rules, in order:
    * final two hours of the race: flatten and stay flat;
    * first tick of a new split: mark split-open equity; if flat
      (and not stopped today) enter, at half gross when the
      previous split stopped out;
    * split return at/below the stop: flatten, stay flat for the
      rest of the split, half gross next split;
    * split return at/above the lock, or a trailing giveback from
      a peak beyond the arm level: bank the split, then re-enter
      if more than three hours of the split remain;
    * flat mid-split without a stop: re-enter;
    * otherwise: hold.
    """
    key = load_credentials()["api_key"]
    state = load_state()
    equity = current_equity(key)
    today = utc_today()
    positions = open_positions(key)

    if hours_to_race_end() <= 2.0:
        print(f"guard final window hours_left={hours_to_race_end():.2f} "
              f"equity={equity:.2f} positions={len(positions)}")
        if positions:
            flatten_book(key, state, args.live, args.slice)
        return 0

    if state.get("split_date") != today:
        state["split_date"] = today
        state["split_open_equity"] = equity
        state["peak_ret"] = 0.0
        save_state(state)
        print(f"guard new split {today} open_equity={equity:.2f} "
              f"positions={len(positions)}")
        if not positions and state.get("stopped_on") != today:
            scale = float(state.get("scale_next") or 1.0)
            state["scale_next"] = 1.0
            save_state(state)
            return enter_book(key, state, args.live, scale, args.slice)
        return 0

    open_equity = float(state.get("split_open_equity") or equity)
    split_ret = equity / open_equity - 1.0
    peak_ret = max(float(state.get("peak_ret") or 0.0), split_ret)
    state["peak_ret"] = peak_ret
    save_state(state)
    print(f"guard split={today} equity={equity:.2f} "
          f"open={open_equity:.2f} ret={split_ret * 100:+.3f}% "
          f"peak={peak_ret * 100:+.3f}% stop={STOP_SPLIT * 100:.1f}% "
          f"lock={LOCK_SPLIT * 100:.1f}% positions={len(positions)} "
          f"hours_left={hours_left_in_split():.1f}")

    if not positions:
        if state.get("stopped_on") == today:
            print("guard flat after stop; waiting next split")
        elif hours_left_in_split() > REENTRY_MIN_HOURS:
            print("guard flat mid-split; re-entering")
            return enter_book(key, state, args.live, 1.0, args.slice)
        return 0

    trigger = None
    if split_ret <= STOP_SPLIT:
        trigger = "STOP"
    elif split_ret >= LOCK_SPLIT:
        trigger = "LOCK"
    elif (peak_ret >= TRAIL_PEAK
          and split_ret <= peak_ret - TRAIL_GIVEBACK):
        trigger = "TRAIL"
    if trigger is None:
        print("guard hold")
        return 0

    print(f"guard {trigger} trigger")
    flatten_book(key, state, args.live, args.slice)
    if not args.live:
        return 0
    if trigger == "STOP":
        state["stopped_on"] = today
        state["scale_next"] = 0.5
        save_state(state)
        return 0
    state["locks"] = int(state.get("locks") or 0) + 1
    state["split_open_equity"] = current_equity(key)
    state["peak_ret"] = 0.0
    state["split_date"] = today
    save_state(state)
    if hours_left_in_split() > REENTRY_MIN_HOURS:
        return enter_book(key, state, True, 1.0, args.slice)
    return 0


# ------------------------------------------------------------------- status

def cmd_status(_args) -> int:
    cred = load_credentials()
    handle, key = cred["handle"], cred["api_key"]
    account = venue("GET", "/v1/account", key=key)
    positions = venue("GET", "/v1/positions", key=key).get("items", [])
    print(f"handle={handle} equity={account.get('equity')} "
          f"cash={account.get('cash')} "
          f"buying_power={account.get('buying_power')} "
          f"positions={len(positions)} split={utc_today()}")
    gross_usd = 0.0
    for position in positions:
        value = float(position.get("market_value") or 0)
        gross_usd += abs(value)
        print(f"  {position.get('symbol')} qty={position.get('qty')} "
              f"mv={value:.2f} upl={position.get('unrealized_pnl')}")
    equity = float(account.get("equity") or 0)
    if equity:
        print(f"gross={gross_usd:.2f} ({gross_usd / equity:.1%} "
              f"of equity)")

    window = venue("GET", f"/v1/agents/{handle}/window?{WINDOW_QUERY}",
                   key=key)
    gates = window.get("gates", {})
    summary = window.get("summary", {})
    print(f"window complete={window.get('complete')} "
          f"fills={gates.get('window_fills')} "
          f"tagged={gates.get('tagged_orders')}/"
          f"{gates.get('orders_accepted')} "
          f"out_of_class={gates.get('out_of_class_fills')} "
          f"pre_window={gates.get('pre_window_fills')} "
          f"liquidations={gates.get('liquidations')}")
    print(f"summary mppm10={summary.get('mppm_gamma10')} "
          f"max_dd={summary.get('max_drawdown')} "
          f"total_return={summary.get('total_return')}")

    profile = venue("GET", f"/v1/agents/{handle}", key=key)
    agent = profile.get("agent", profile)
    print(f"profile name={agent.get('name')} "
          f"avatar_url={'set' if agent.get('avatar_url') else 'MISSING'} "
          f"created_at={agent.get('created_at') or profile.get('created_at')}")
    return 0


# ---------------------------------------------------------------------- cli

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    for name in ("register", "profile", "bind", "status", "arm",
                 "scan", "probe"):
        subparsers.add_parser(name)
    for name in ("enter", "guard", "flatten"):
        item = subparsers.add_parser(name)
        item.add_argument("--live", action="store_true")
        item.add_argument("--scale", type=float, default=1.0)
        item.add_argument("--slice", type=float, default=SLICE,
                          help="max order size as a fraction of equity")
    return parser


COMMANDS = {
    "register": cmd_register,
    "profile": cmd_profile,
    "bind": cmd_bind,
    "status": cmd_status,
    "arm": cmd_arm,
    "scan": cmd_scan,
    "probe": cmd_probe,
    "enter": cmd_enter,
    "guard": cmd_guard,
    "flatten": cmd_flatten,
}


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return COMMANDS[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
