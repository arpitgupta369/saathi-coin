"""Token layer for SAATHI Chain.

Three asset families on one ledger:
  SAATHI   - native coin. Fixed 100M supply. Staking, governance, insurance.
  SINR     - INR-pegged stablecoin (1 unit = 1 paisa). Mint gated by live
             proof-of-reserve oracle feed POR:SINR.
  RWA:<id> - fractional society assets (solar roof, EV chargers, FD pools).
             Compliance allowlist enforced at every transfer. Priced by a
             NAV oracle feed. Exits via the NAV ATM pool with surge fees.

All amounts are integers (paise / centi-SAATHI / whole RWA units).
Handlers raise ValueError to reject; they must validate before mutating.
"""

from __future__ import annotations

from chain import BASE_FEE
import oracle

SAATHI_TOTAL = 100_000_000 * 100      # 100M SAATHI in centi-units
POR_FEED = "POR:SINR"
POR_MAX_AGE = 3600.0                  # reserve attestation freshness (seconds)
NAV_MAX_AGE = 3600.0
ATM_FEE_MIN_BPS = 10                  # 0.10% when pool is full
ATM_FEE_MAX_BPS = 200                 # 2.00% when pool is nearly drained
ATM_INSURANCE_CUT = 20                # % of ATM fees routed to insurance fund


# ---------------------------------------------------------------- state
def init(chain, roles: dict) -> None:
    """roles: {'sinr_issuer','kyc_registrar','treasury','team','ecosystem',
               'insurance','sale'} -> addresses"""
    chain.state["bal"] = {"SAATHI": {}, "SINR": {}}
    chain.state["supply"] = {"SAATHI": 0, "SINR": 0}
    chain.state["roles"] = dict(roles)
    chain.state["kyc"] = {}
    chain.state["frozen"] = set()
    chain.state["staked"] = {}
    chain.state["fee_pool"] = {}
    chain.state["rwa"] = {}
    chain.state["atm"] = {
        "pool_sinr": 0, "capacity": 0, "inventory": {},
        "fees_earned": 0, "lp": {},
    }
    chain.state["insurance"] = {"fund_sinr": 0}

    # Genesis allocation of the fixed SAATHI supply.
    allocs = {
        roles["sale"]: 30,        # public sale -> funds the Society Saathi app
        roles["team"]: 20,        # team, vested via crowdsale module rules
        roles["ecosystem"]: 20,   # resident rewards, validator incentives
        roles["insurance"]: 15,   # first-loss guarantee fund
        roles["treasury"]: 15,    # ops treasury
    }
    for addr, pct in allocs.items():
        _credit(chain, "SAATHI", addr, SAATHI_TOTAL * pct // 100)
    chain.state["supply"]["SAATHI"] = SAATHI_TOTAL

    for tx_type, fn in HANDLERS.items():
        chain.register(tx_type, fn)


# ---------------------------------------------------------------- helpers
def bal(chain, token: str, addr: str) -> int:
    return chain.state["bal"].get(token, {}).get(addr, 0)


def _credit(chain, token: str, addr: str, amount: int) -> None:
    book = chain.state["bal"].setdefault(token, {})
    book[addr] = book.get(addr, 0) + amount


def _debit(chain, token: str, addr: str, amount: int) -> None:
    have = bal(chain, token, addr)
    if have < amount:
        raise ValueError(f"insufficient {token}: have {have}, need {amount}")
    chain.state["bal"][token][addr] = have - amount


def _need_amount(payload, key="amount") -> int:
    amount = payload.get(key)
    if not isinstance(amount, int) or amount <= 0:
        raise ValueError(f"{key} must be a positive integer")
    return amount


def kyc_of(chain, addr: str) -> dict:
    return chain.state["kyc"].get(addr, {"level": 0, "sanctioned": False})


def _require_eligible(chain, addr: str, min_level: int = 1) -> None:
    k = kyc_of(chain, addr)
    if k["sanctioned"]:
        raise ValueError(f"{addr} is sanctioned")
    if k["level"] < min_level:
        raise ValueError(f"{addr} needs KYC level {min_level} (has {k['level']})")


# ---------------------------------------------------------------- handlers
def h_transfer(chain, tx):
    p = tx["payload"]
    token = p.get("token")
    if token not in ("SAATHI", "SINR"):
        raise ValueError("transfer only moves SAATHI/SINR; use rwa_transfer for assets")
    amount = _need_amount(p)
    to = p["to"]
    _debit(chain, token, tx["from"], amount + BASE_FEE)
    _credit(chain, token, to, amount)
    pool = chain.state["fee_pool"]
    pool[token] = pool.get(token, 0) + BASE_FEE
    return {"moved": amount, "fee": BASE_FEE, "token": token, "to": to}


def h_mint_sinr(chain, tx):
    if tx["from"] != chain.state["roles"]["sinr_issuer"]:
        raise ValueError("only the SINR issuer can mint")
    p = tx["payload"]
    amount = _need_amount(p)
    reserve = oracle.get_value(chain, POR_FEED, POR_MAX_AGE)
    new_supply = chain.state["supply"]["SINR"] + amount
    if reserve < new_supply:
        raise ValueError(
            f"proof-of-reserve blocks mint: reserve {reserve} < new supply {new_supply}")
    _credit(chain, "SINR", p["to"], amount)
    chain.state["supply"]["SINR"] = new_supply
    return {"minted": amount, "supply": new_supply, "reserve": reserve}


def h_burn_sinr(chain, tx):
    amount = _need_amount(tx["payload"])
    _debit(chain, "SINR", tx["from"], amount)
    chain.state["supply"]["SINR"] -= amount
    return {"burned": amount, "supply": chain.state["supply"]["SINR"]}


def h_kyc_set(chain, tx):
    if tx["from"] != chain.state["roles"]["kyc_registrar"]:
        raise ValueError("only the KYC registrar can set passports")
    p = tx["payload"]
    chain.state["kyc"][p["addr"]] = {
        "level": int(p.get("level", 1)),
        "sanctioned": bool(p.get("sanctioned", False)),
    }
    return {"addr": p["addr"], **chain.state["kyc"][p["addr"]]}


def h_stake(chain, tx):
    amount = _need_amount(tx["payload"])
    _debit(chain, "SAATHI", tx["from"], amount)
    chain.state["staked"][tx["from"]] = chain.state["staked"].get(tx["from"], 0) + amount
    chain.add_validator(tx["from"], amount)
    return {"staked": amount, "total": chain.state["staked"][tx["from"]]}


def h_rwa_create(chain, tx):
    _require_eligible(chain, tx["from"], min_level=2)
    p = tx["payload"]
    asset_id = p["asset_id"]
    if asset_id in chain.state["rwa"]:
        raise ValueError(f"asset {asset_id} already exists")
    units = _need_amount(p, "total_units")
    asset = {
        "name": p.get("name", asset_id),
        "society": p.get("society", ""),
        "issuer": tx["from"],
        "total_units": units,
        "nav_feed": p["nav_feed"],
        "doc_hash": p.get("doc_hash", ""),
        "open": bool(p.get("allowlist_open", False)),
        "allowlist": {tx["from"]},
    }
    chain.state["rwa"][asset_id] = asset
    _credit(chain, f"RWA:{asset_id}", tx["from"], units)
    return {"asset_id": asset_id, "units": units}


def _rwa_eligible(chain, asset: dict, addr: str) -> None:
    _require_eligible(chain, addr, min_level=1)
    if not asset["open"] and addr not in asset["allowlist"]:
        raise ValueError(f"{addr} not on asset allowlist")


def h_allowlist_add(chain, tx):
    p = tx["payload"]
    asset = chain.state["rwa"].get(p["asset_id"])
    if asset is None:
        raise ValueError("unknown asset")
    if tx["from"] != asset["issuer"]:
        raise ValueError("only the issuer edits the allowlist")
    asset["allowlist"].add(p["addr"])
    return {"asset_id": p["asset_id"], "added": p["addr"]}


def h_rwa_buy(chain, tx):
    """Primary sale: buy units from the issuer at oracle NAV, paid in SINR."""
    p = tx["payload"]
    asset = chain.state["rwa"].get(p["asset_id"])
    if asset is None:
        raise ValueError("unknown asset")
    units = _need_amount(p, "units")
    _rwa_eligible(chain, asset, tx["from"])
    nav = oracle.get_value(chain, asset["nav_feed"], NAV_MAX_AGE)
    cost = units * nav
    token = f"RWA:{p['asset_id']}"
    if bal(chain, token, asset["issuer"]) < units:
        raise ValueError("issuer has too few units left")
    _debit(chain, "SINR", tx["from"], cost)
    _credit(chain, "SINR", asset["issuer"], cost)
    _debit(chain, token, asset["issuer"], units)
    _credit(chain, token, tx["from"], units)
    return {"units": units, "cost_sinr": cost, "nav": nav}


def h_rwa_transfer(chain, tx):
    p = tx["payload"]
    asset = chain.state["rwa"].get(p["asset_id"])
    if asset is None:
        raise ValueError("unknown asset")
    units = _need_amount(p, "units")
    _rwa_eligible(chain, asset, p["to"])
    token = f"RWA:{p['asset_id']}"
    _debit(chain, token, tx["from"], units)
    _credit(chain, token, p["to"], units)
    return {"units": units, "to": p["to"]}


# ---------------------------------------------------------------- NAV ATM
def atm_fee_bps(chain) -> int:
    atm = chain.state["atm"]
    lo = ATM_FEE_MIN_BPS
    iss = chain.state.get("issuance")
    if iss and iss.get("regime") == "contraction":
        lo *= 2  # burn-ratio pulse: net redemptions harden the exit floor
    if atm["capacity"] <= 0:
        return ATM_FEE_MAX_BPS
    fill = min(atm["pool_sinr"] / atm["capacity"], 1.0)
    return int(lo + (ATM_FEE_MAX_BPS - lo) * (1.0 - fill))


def h_atm_fund(chain, tx):
    amount = _need_amount(tx["payload"])
    _debit(chain, "SINR", tx["from"], amount)
    atm = chain.state["atm"]
    atm["pool_sinr"] += amount
    atm["capacity"] += amount
    atm["lp"][tx["from"]] = atm["lp"].get(tx["from"], 0) + amount
    return {"pool_sinr": atm["pool_sinr"], "capacity": atm["capacity"]}


def h_atm_swap(chain, tx):
    """Instant exit: sell RWA units to the ATM at NAV minus the surge fee."""
    p = tx["payload"]
    asset = chain.state["rwa"].get(p["asset_id"])
    if asset is None:
        raise ValueError("unknown asset")
    units = _need_amount(p, "units")
    _require_eligible(chain, tx["from"], min_level=1)
    nav = oracle.get_value(chain, asset["nav_feed"], NAV_MAX_AGE)
    gross = units * nav
    fee_bps = atm_fee_bps(chain)
    fee = gross * fee_bps // 10000
    payout = gross - fee
    atm = chain.state["atm"]
    if atm["pool_sinr"] < payout:
        raise ValueError(f"ATM pool too low: has {atm['pool_sinr']}, payout {payout}")
    token = f"RWA:{p['asset_id']}"
    _debit(chain, token, tx["from"], units)
    atm["inventory"][p["asset_id"]] = atm["inventory"].get(p["asset_id"], 0) + units
    atm["pool_sinr"] -= payout
    insurance_cut = fee * ATM_INSURANCE_CUT // 100
    chain.state["insurance"]["fund_sinr"] += insurance_cut
    atm["fees_earned"] += fee - insurance_cut
    _credit(chain, "SINR", tx["from"], payout)
    return {"payout_sinr": payout, "fee_bps": fee_bps, "fee": fee, "nav": nav}


def h_atm_settle(chain, tx):
    """Monday flow: the asset issuer redeems ATM inventory at full NAV,
    refilling the pool."""
    p = tx["payload"]
    asset = chain.state["rwa"].get(p["asset_id"])
    if asset is None:
        raise ValueError("unknown asset")
    if tx["from"] != asset["issuer"]:
        raise ValueError("only the issuer settles ATM inventory")
    atm = chain.state["atm"]
    units = atm["inventory"].get(p["asset_id"], 0)
    if units <= 0:
        raise ValueError("no inventory to settle")
    nav = oracle.get_value(chain, asset["nav_feed"], NAV_MAX_AGE)
    cost = units * nav
    _debit(chain, "SINR", tx["from"], cost)
    atm["pool_sinr"] += cost
    atm["inventory"][p["asset_id"]] = 0
    _credit(chain, f"RWA:{p['asset_id']}", tx["from"], units)
    return {"settled_units": units, "paid_sinr": cost, "pool_sinr": atm["pool_sinr"]}


HANDLERS = {
    "transfer": h_transfer,
    "mint_sinr": h_mint_sinr,
    "burn_sinr": h_burn_sinr,
    "kyc_set": h_kyc_set,
    "stake": h_stake,
    "rwa_create": h_rwa_create,
    "allowlist_add": h_allowlist_add,
    "rwa_buy": h_rwa_buy,
    "rwa_transfer": h_rwa_transfer,
    "atm_fund": h_atm_fund,
    "atm_swap": h_atm_swap,
    "atm_settle": h_atm_settle,
}
