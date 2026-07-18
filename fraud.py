"""Fraud detection engine for SAATHI Chain.

Runs as a pre-apply hook on every transaction. Two jobs:
  1. BLOCK: frozen or blacklisted senders never execute.
  2. SCORE: heuristic rules raise an account's risk score and emit alerts
     the Society Saathi ops console can act on. At risk >= 100 the account
     is auto-frozen pending review.

Rules:
  velocity     - too many transfers in a short window
  large-new    - first-ever transfer is unusually large
  structuring  - repeated transfers just under the reporting threshold
  circular     - money loops back to the sender within a few hops
  taint        - counterparty is blacklisted
"""

from __future__ import annotations

import time
from collections import deque

VEL_WINDOW = 60.0        # seconds
VEL_MAX = 8              # transfers allowed per window
LARGE_NEW = 10_000_000   # Rs 1,00,000 in paise
STRUCT_THRESHOLD = 5_000_000   # Rs 50,000 reporting threshold (paise)
STRUCT_BAND = 0.90       # 90-100% of threshold counts as structuring
STRUCT_MIN_COUNT = 3
CYCLE_WINDOW = 300.0     # seconds of edges kept for loop detection
AUTO_FREEZE_AT = 100

WATCHED = {"transfer", "rwa_transfer", "atm_swap"}


def init(chain, ops: str) -> None:
    chain.state["fraud"] = {
        "ops": ops,
        "risk": {},
        "alerts": [],
        "blacklist": set(),
        "tx_times": {},          # addr -> deque of timestamps
        "vel_alert_ts": {},      # addr -> last velocity alert (cooldown)
        "edges": deque(),        # (ts, from, to, amount) for cycle detection
        "seen_senders": set(),
        "amount_log": deque(maxlen=5000),   # training data for thresholds
        "large_new_threshold": None,        # None -> static LARGE_NEW default
    }
    chain.add_pre_apply_hook(hook)
    chain.register("fraud_blacklist", h_blacklist)
    chain.register("fraud_freeze", h_freeze)
    chain.register("fraud_unfreeze", h_unfreeze)


# ---------------------------------------------------------------- ops txs
def _require_ops(chain, tx):
    if tx["from"] != chain.state["fraud"]["ops"]:
        raise ValueError("only fraud ops can do this")


def h_blacklist(chain, tx):
    _require_ops(chain, tx)
    addr = tx["payload"]["addr"]
    chain.state["fraud"]["blacklist"].add(addr)
    chain.state["frozen"].add(addr)
    return {"blacklisted": addr}


def h_freeze(chain, tx):
    _require_ops(chain, tx)
    addr = tx["payload"]["addr"]
    chain.state["frozen"].add(addr)
    return {"frozen": addr}


def h_unfreeze(chain, tx):
    _require_ops(chain, tx)
    addr = tx["payload"]["addr"]
    chain.state["frozen"].discard(addr)
    chain.state["fraud"]["risk"][addr] = 0
    return {"unfrozen": addr}


# ---------------------------------------------------------------- scoring
def _alert(chain, rule: str, addr: str, points: int, detail: str) -> None:
    f = chain.state["fraud"]
    f["risk"][addr] = f["risk"].get(addr, 0) + points
    f["alerts"].append({
        "ts": time.time(), "rule": rule, "addr": addr,
        "points": points, "risk": f["risk"][addr], "detail": detail,
    })
    if f["risk"][addr] >= AUTO_FREEZE_AT and addr not in chain.state["frozen"]:
        chain.state["frozen"].add(addr)
        f["alerts"].append({
            "ts": time.time(), "rule": "auto-freeze", "addr": addr,
            "points": 0, "risk": f["risk"][addr],
            "detail": f"risk {f['risk'][addr]} >= {AUTO_FREEZE_AT}, frozen pending review",
        })


def _amount_of(tx) -> int:
    p = tx["payload"]
    if tx["type"] == "transfer":
        return p.get("amount", 0) if isinstance(p.get("amount"), int) else 0
    return 0


def _to_of(tx) -> str | None:
    return tx["payload"].get("to")


def hook(chain, tx) -> str | None:
    """Return a string to block the tx, None to let it through."""
    f = chain.state["fraud"]
    sender = tx["from"]

    if sender in f["blacklist"]:
        return "sender is blacklisted"
    if sender in chain.state["frozen"] and tx["type"] in WATCHED:
        return "account frozen pending fraud review"

    if tx["type"] not in WATCHED:
        return None

    now = time.time()
    to = _to_of(tx)
    amount = _amount_of(tx)

    # taint: dealing with a blacklisted counterparty
    if to and to in f["blacklist"]:
        _alert(chain, "taint", sender, 20, f"sent to blacklisted {to[:14]}...")
        return "recipient is blacklisted"

    # velocity: alert once per window when the threshold is crossed.
    # A burst alone must never compound into an auto-freeze (a payroll
    # batch is not a fraud ring) — round-1 testing froze the treasury here.
    times = f["tx_times"].setdefault(sender, deque())
    while times and now - times[0] > VEL_WINDOW:
        times.popleft()
    times.append(now)
    if (len(times) > VEL_MAX
            and now - f["vel_alert_ts"].get(sender, 0.0) > VEL_WINDOW):
        f["vel_alert_ts"][sender] = now
        _alert(chain, "velocity", sender, 15,
               f"{len(times)} transfers inside {int(VEL_WINDOW)}s")

    # large first transfer (threshold is trainable — see train())
    if amount > 0:
        f["amount_log"].append(amount)
    threshold = f["large_new_threshold"] or LARGE_NEW
    if sender not in f["seen_senders"]:
        f["seen_senders"].add(sender)
        if amount >= threshold:
            _alert(chain, "large-new", sender, 25,
                   f"first transfer of {amount} paise (threshold {threshold})")

    # structuring: several transfers just under the threshold
    if STRUCT_THRESHOLD * STRUCT_BAND <= amount < STRUCT_THRESHOLD:
        band = [1 for (ets, efrom, _eto, eamt) in f["edges"]
                if efrom == sender and now - ets <= CYCLE_WINDOW
                and STRUCT_THRESHOLD * STRUCT_BAND <= eamt < STRUCT_THRESHOLD]
        if len(band) + 1 >= STRUCT_MIN_COUNT:
            _alert(chain, "structuring", sender, 30,
                   f"{len(band) + 1} transfers at 90-100% of threshold")

    # circular flow: does money return to the sender within 3 hops?
    if to:
        while f["edges"] and now - f["edges"][0][0] > CYCLE_WINDOW:
            f["edges"].popleft()
        f["edges"].append((now, sender, to, amount))
        if _has_cycle(f["edges"], sender, to):
            _alert(chain, "circular", sender, 40,
                   f"funds loop back to {sender[:14]}... within 3 hops")

    return None


def train(chain, min_samples: int = 50) -> dict:
    """Calibrate the large-transfer threshold from observed traffic:
    p99 of logged amounts times a safety factor, floored at Rs 5,000.
    Statistical calibration, not ML — but it adapts the engine to the
    society's real payment sizes instead of a hardcoded guess."""
    f = chain.state["fraud"]
    amounts = sorted(f["amount_log"])
    if len(amounts) < min_samples:
        raise ValueError(
            f"need at least {min_samples} observed transfers, have {len(amounts)}")
    p99 = amounts[min(int(len(amounts) * 0.99), len(amounts) - 1)]
    threshold = max(p99 * 2, 5_000 * 100)
    f["large_new_threshold"] = threshold
    return {"samples": len(amounts), "p99": p99,
            "threshold": threshold, "static_default": LARGE_NEW}


def _has_cycle(edges, origin: str, first_hop: str) -> bool:
    """origin -> first_hop already recorded; look for a path back to origin
    in at most 2 more hops using recent edges."""
    adj = {}
    for _ts, efrom, eto, _amt in edges:
        adj.setdefault(efrom, set()).add(eto)
    frontier = {first_hop}
    for _ in range(2):
        nxt = set()
        for node in frontier:
            for peer in adj.get(node, ()):
                if peer == origin:
                    return True
                nxt.add(peer)
        frontier = nxt
    return False
