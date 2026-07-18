"""USDT-style issuance engine for SINR.

Modeled on Tether's primary market:
  - Only registered Authorized Participants (exchanges, OTC desks) deal with
    the treasury. Retail touches SINR only on secondary venues.
  - Fiat wires into the omnibus bank ledger -> equivalent SINR mints 1:1.
  - Redemptions burn the full amount; fiat wired out = amount minus fee
    (0.1%, min Rs 1,000), Rs 5,00,000 minimum redemption (USDT: $100k min,
    0.1% / $1,000 min fee).
  - Every mint and burn is logged and served on the transparency endpoint.

Robustness beyond USDT (the creative part): the *burn-ratio pulse*.
The chain watches trailing mint vs burn volume. When redemptions outpace
issuance ("contraction"), defenses auto-harden: new issuance needs a 102%
reserve buffer and the NAV ATM's floor fee doubles. USDT is passive about
outflows; SINR reacts to them.
"""

from __future__ import annotations

import time

import oracle
from tokens import (POR_FEED, POR_MAX_AGE, _credit, _debit, _need_amount)

MIN_REDEEM = 5_00_000 * 100        # Rs 5,00,000 in paise
REDEEM_FEE_BPS = 10                # 0.1%
MIN_FEE = 1_000 * 100              # Rs 1,000 in paise
CONTRACTION_BUFFER_PCT = 102       # reserve required to issue during outflows
PULSE_WINDOW = 86400.0             # trailing window for the pulse (seconds)
CONTRACTION_AT = 1.15              # burns/mints above this -> contraction
EXPANSION_AT = 0.85                # below this -> expansion


def init(chain, bank_paise: int) -> None:
    chain.state["issuance"] = {
        "aps": {},                 # addr -> {name, issued, redeemed}
        "bank": bank_paise,        # omnibus fiat reserve ledger (paise)
        "fee_revenue": 0,          # fiat kept from redemption fees
        "mints": [],               # (ts, ap, amount)
        "burns": [],               # (ts, ap, amount, fee)
        "regime": "balanced",
    }
    chain.register("ap_add", h_ap_add)
    chain.register("fiat_deposit", h_fiat_deposit)
    chain.register("ap_issue", h_ap_issue)
    chain.register("ap_redeem", h_ap_redeem)


def _iss(chain):
    return chain.state["issuance"]


def _require_issuer(chain, tx):
    if tx["from"] != chain.state["roles"]["sinr_issuer"]:
        raise ValueError("only the SINR issuer (treasury desk) can do this")


def _require_ap(chain, tx):
    if tx["from"] not in _iss(chain)["aps"]:
        raise ValueError("not a registered authorized participant")


def h_ap_add(chain, tx):
    _require_issuer(chain, tx)
    p = tx["payload"]
    _iss(chain)["aps"][p["addr"]] = {"name": p.get("name", "AP"),
                                     "issued": 0, "redeemed": 0}
    return {"ap": p["addr"], "name": p.get("name", "AP")}


def h_fiat_deposit(chain, tx):
    """Bank attestor records an AP's INR wire into the omnibus account."""
    _require_issuer(chain, tx)
    p = tx["payload"]
    if p.get("ap") not in _iss(chain)["aps"]:
        raise ValueError("deposit must come from a registered AP")
    amount = _need_amount(p)
    _iss(chain)["bank"] += amount
    return {"bank": _iss(chain)["bank"], "deposited": amount}


def h_ap_issue(chain, tx):
    """Mint SINR 1:1 to the requesting AP against the fiat ledger.
    Double-gated: internal bank ledger AND the external oracle attestation
    must both cover the new supply."""
    _require_ap(chain, tx)
    iss = _iss(chain)
    amount = _need_amount(tx["payload"])
    new_supply = chain.state["supply"]["SINR"] + amount
    required = new_supply
    if iss["regime"] == "contraction":
        required = new_supply * CONTRACTION_BUFFER_PCT // 100
    if iss["bank"] < required:
        raise ValueError(
            f"bank ledger {iss['bank']} below required {required} "
            f"({'102% contraction buffer' if required != new_supply else '1:1'})")
    attested = oracle.get_value(chain, POR_FEED, POR_MAX_AGE)
    if attested < new_supply:
        raise ValueError(
            f"attested reserve {attested} below new supply {new_supply}")
    _credit(chain, "SINR", tx["from"], amount)
    chain.state["supply"]["SINR"] = new_supply
    iss["mints"].append((time.time(), tx["from"], amount))
    iss["aps"][tx["from"]]["issued"] += amount
    _update_regime(chain)
    return {"minted": amount, "supply": new_supply, "regime": iss["regime"]}


def h_ap_redeem(chain, tx):
    """Burn the full amount; wire out amount minus fee. Redemptions are
    never gated by the pulse — exits always work (that is the whole point)."""
    _require_ap(chain, tx)
    iss = _iss(chain)
    amount = _need_amount(tx["payload"])
    if amount < MIN_REDEEM:
        raise ValueError(f"minimum redemption is {MIN_REDEEM} paise (Rs 5,00,000)")
    if iss["bank"] < amount:
        raise ValueError("bank ledger cannot cover this redemption")
    fee = max(amount * REDEEM_FEE_BPS // 10000, MIN_FEE)
    _debit(chain, "SINR", tx["from"], amount)
    chain.state["supply"]["SINR"] -= amount
    iss["bank"] -= amount
    iss["fee_revenue"] += fee
    wired = amount - fee
    iss["burns"].append((time.time(), tx["from"], amount, fee))
    iss["aps"][tx["from"]]["redeemed"] += amount
    _update_regime(chain)
    return {"burned": amount, "fee": fee, "wired_out": wired,
            "supply": chain.state["supply"]["SINR"], "regime": iss["regime"]}


# ------------------------------------------------------------------ pulse
def _update_regime(chain) -> None:
    iss = _iss(chain)
    now = time.time()
    minted = sum(a for ts, _ap, a in iss["mints"] if now - ts <= PULSE_WINDOW)
    burned = sum(a for ts, _ap, a, _f in iss["burns"] if now - ts <= PULSE_WINDOW)
    if minted == 0 and burned == 0:
        iss["regime"] = "balanced"
        return
    ratio = burned / minted if minted else float("inf")
    if ratio > CONTRACTION_AT:
        iss["regime"] = "contraction"
    elif ratio < EXPANSION_AT:
        iss["regime"] = "expansion"
    else:
        iss["regime"] = "balanced"


def pulse(chain) -> dict:
    iss = _iss(chain)
    now = time.time()
    minted = sum(a for ts, _ap, a in iss["mints"] if now - ts <= PULSE_WINDOW)
    burned = sum(a for ts, _ap, a, _f in iss["burns"] if now - ts <= PULSE_WINDOW)
    return {"minted_24h": minted, "burned_24h": burned,
            "burn_ratio": round(burned / minted, 3) if minted else None,
            "regime": iss["regime"]}


def transparency(chain) -> dict:
    """The tether.to/transparency analog."""
    iss = _iss(chain)
    supply = chain.state["supply"]["SINR"]
    return {
        "sinr_supply": supply,
        "bank_reserve": iss["bank"],
        "backing_ratio": round(iss["bank"] / supply, 4) if supply else None,
        "fee_revenue": iss["fee_revenue"],
        "authorized_participants": [
            {"name": v["name"], "issued": v["issued"], "redeemed": v["redeemed"]}
            for v in iss["aps"].values()],
        "recent_mints": [{"ts": t, "amount": a} for t, _p, a in iss["mints"][-10:]],
        "recent_burns": [{"ts": t, "amount": a, "fee": f}
                         for t, _p, a, f in iss["burns"][-10:]],
        "pulse": pulse(chain),
        "params": {"min_redeem": MIN_REDEEM, "redeem_fee_bps": REDEEM_FEE_BPS,
                   "min_fee": MIN_FEE,
                   "contraction_buffer_pct": CONTRACTION_BUFFER_PCT},
    }
