"""Crowdsale module — how the Society Saathi app raises funds on-chain.

The treasury opens sale rounds. KYC'd buyers pay SINR (which lands in the
app treasury as working capital) and receive a vested SAATHI allocation:
nothing before the cliff, then linear vesting. Tokens come out of the
genesis 'sale' allocation, held in an on-chain escrow until claimed.
"""

from __future__ import annotations

import time

import tokens
from tokens import _credit, _debit, _need_amount, _require_eligible

ESCROW = "sx_sale_escrow"


def init(chain) -> None:
    chain.state["sale"] = {"rounds": {}, "allocations": {}, "raised_sinr": 0}
    chain.register("sale_open", h_open)
    chain.register("sale_buy", h_buy)
    chain.register("sale_claim", h_claim)


def h_open(chain, tx):
    if tx["from"] != chain.state["roles"]["treasury"]:
        raise ValueError("only the treasury opens sale rounds")
    p = tx["payload"]
    rid = p["round_id"]
    if rid in chain.state["sale"]["rounds"]:
        raise ValueError(f"round {rid} exists")
    price = _need_amount(p, "price_paise")          # paise per whole SAATHI
    cap = _need_amount(p, "cap_saathi_centi")       # centi-SAATHI for sale
    rnd = {
        "price_paise": price,
        "cap": cap,
        "sold": 0,
        "open_ts": float(p.get("open_ts", time.time())),
        "close_ts": float(p.get("close_ts", time.time() + 30 * 86400)),
        "cliff_s": float(p.get("cliff_s", 0)),
        "vest_s": float(p.get("vest_s", 1)),
    }
    # move the round's inventory from the sale wallet into escrow up front
    _debit(chain, "SAATHI", chain.state["roles"]["sale"], cap)
    _credit(chain, "SAATHI", ESCROW, cap)
    chain.state["sale"]["rounds"][rid] = rnd
    return {"round_id": rid, **{k: rnd[k] for k in ("price_paise", "cap")}}


def h_buy(chain, tx):
    p = tx["payload"]
    rnd = chain.state["sale"]["rounds"].get(p["round_id"])
    if rnd is None:
        raise ValueError("unknown round")
    now = time.time()
    if not (rnd["open_ts"] <= now <= rnd["close_ts"]):
        raise ValueError("round not open")
    _require_eligible(chain, tx["from"], min_level=1)
    spend = _need_amount(p, "spend_sinr")
    got_centi = spend * 100 // rnd["price_paise"]
    if got_centi <= 0:
        raise ValueError("spend too small for one centi-SAATHI")
    if rnd["sold"] + got_centi > rnd["cap"]:
        raise ValueError(f"round cap: only {rnd['cap'] - rnd['sold']} centi-SAATHI left")
    _debit(chain, "SINR", tx["from"], spend)
    _credit(chain, "SINR", chain.state["roles"]["treasury"], spend)
    rnd["sold"] += got_centi
    chain.state["sale"]["raised_sinr"] += spend
    allocs = chain.state["sale"]["allocations"].setdefault(tx["from"], {})
    a = allocs.setdefault(p["round_id"], {"total": 0, "claimed": 0, "start_ts": now})
    a["total"] += got_centi
    return {"bought_centi_saathi": got_centi, "spent_sinr": spend,
            "round_sold": rnd["sold"]}


def vested_now(rnd: dict, alloc: dict, now: float | None = None) -> int:
    now = now if now is not None else time.time()
    elapsed = now - alloc["start_ts"] - rnd["cliff_s"]
    if elapsed <= 0:
        return 0
    frac = min(elapsed / rnd["vest_s"], 1.0)
    return int(alloc["total"] * frac)


def h_claim(chain, tx):
    p = tx["payload"]
    rnd = chain.state["sale"]["rounds"].get(p["round_id"])
    alloc = chain.state["sale"]["allocations"].get(tx["from"], {}).get(p["round_id"])
    if rnd is None or alloc is None:
        raise ValueError("no allocation in that round")
    claimable = vested_now(rnd, alloc) - alloc["claimed"]
    if claimable <= 0:
        raise ValueError("nothing vested yet")
    _debit(chain, "SAATHI", ESCROW, claimable)
    _credit(chain, "SAATHI", tx["from"], claimable)
    alloc["claimed"] += claimable
    return {"claimed_centi_saathi": claimable,
            "remaining": alloc["total"] - alloc["claimed"]}
