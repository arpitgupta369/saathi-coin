"""On-chain exchange for SAATHI Chain — the "listed on an exchange" piece.

Escrowed limit orders with price-time-priority matching. Funds move into
book escrow at placement (no naked orders), trades execute at the maker's
price with any price improvement refunded to the taker, and RWA pairs
enforce the same KYC rules as direct transfers.

sim_market() plays N days of exchange life: net fiat inflows/outflows at
the AP drive ap_issue / ap_redeem (supply tracks demand exactly the way
USDT's supply tracks primary-market flows), while traders cross orders on
the book to generate secondary volume.
"""

from __future__ import annotations

import math
import random
import time

import tokens
from tokens import _credit, _debit, _need_amount, bal

TRADE_LOG_MAX = 2000


def init(chain) -> None:
    chain.state["dex"] = {"books": {}, "orders": {}, "trades": [], "next_oid": 1}
    chain.register("order_place", h_place)
    chain.register("order_cancel", h_cancel)


def _split(chain, pair: str):
    if "/" not in pair:
        raise ValueError("pair must look like BASE/QUOTE")
    base, quote = pair.rsplit("/", 1)
    known = set(chain.state["bal"].keys()) | {
        f"RWA:{aid}" for aid in chain.state["rwa"]}
    if base not in known or quote not in known:
        raise ValueError(f"unknown token in pair {pair}")
    if base == quote:
        raise ValueError("base and quote must differ")
    return base, quote


def _book(chain, pair: str) -> dict:
    return chain.state["dex"]["books"].setdefault(pair, {"bids": [], "asks": []})


def _unit(base: str) -> int:
    """Ledger units per one order unit: orders are quoted in whole
    SAATHI/SINR (ledger holds centi/paise) and in whole RWA units."""
    return 100 if base in ("SAATHI", "SINR") else 1


def h_place(chain, tx):
    p = tx["payload"]
    pair = p.get("pair", "")
    base, quote = _split(chain, pair)
    side = p.get("side")
    if side not in ("buy", "sell"):
        raise ValueError("side must be buy or sell")
    price = _need_amount(p, "price")   # quote units per base unit
    qty = _need_amount(p, "qty")       # base units
    if base.startswith("RWA:") and side == "buy":
        asset = chain.state["rwa"][base[4:]]
        tokens._rwa_eligible(chain, asset, tx["from"])

    # escrow up front — no naked orders
    if side == "buy":
        _debit(chain, quote, tx["from"], price * qty)
    else:
        _debit(chain, base, tx["from"], qty * _unit(base))

    dex = chain.state["dex"]
    order = {"oid": dex["next_oid"], "ts": time.time(), "owner": tx["from"],
             "pair": pair, "side": side, "price": price, "qty": qty, "left": qty}
    dex["next_oid"] += 1
    book = _book(chain, pair)
    fills = _match(chain, order, book, base, quote)
    if order["left"] > 0:
        rest = book["bids"] if side == "buy" else book["asks"]
        rest.append(order)
        rest.sort(key=lambda o: (-o["price"], o["ts"]) if side == "buy"
                  else (o["price"], o["ts"]))
    dex["orders"][order["oid"]] = order
    return {"oid": order["oid"], "filled": qty - order["left"],
            "resting": order["left"], "fills": fills}


def _match(chain, order, book, base, quote):
    fills = []
    opposite = book["asks"] if order["side"] == "buy" else book["bids"]
    while order["left"] > 0 and opposite:
        maker = opposite[0]
        crosses = (maker["price"] <= order["price"] if order["side"] == "buy"
                   else maker["price"] >= order["price"])
        if not crosses:
            break
        if maker["owner"] == order["owner"]:
            # self-trade prevention: wash trades print fake volume, and the
            # burn-ratio pulse trusts volume — stop matching, rest the order,
            # and tell the fraud engine someone tried
            import fraud
            fraud._alert(chain, "wash-trade", order["owner"], 10,
                         f"self-match attempt on {order['pair']}")
            break
        fill = min(order["left"], maker["left"])
        trade_price = maker["price"]
        if order["side"] == "buy":
            # maker escrowed base; taker escrowed quote at taker price
            _credit(chain, base, order["owner"], fill * _unit(base))
            _credit(chain, quote, maker["owner"], trade_price * fill)
            improvement = (order["price"] - trade_price) * fill
            if improvement > 0:
                _credit(chain, quote, order["owner"], improvement)
            buyer, seller = order["owner"], maker["owner"]
        else:
            # maker escrowed quote at maker price; taker escrowed base
            _credit(chain, quote, order["owner"], trade_price * fill)
            _credit(chain, base, maker["owner"], fill * _unit(base))
            buyer, seller = maker["owner"], order["owner"]
        order["left"] -= fill
        maker["left"] -= fill
        trades = chain.state["dex"]["trades"]
        trades.append({"ts": time.time(), "pair": order["pair"],
                       "price": trade_price, "qty": fill,
                       "buyer": buyer, "seller": seller})
        del trades[:-TRADE_LOG_MAX]
        fills.append({"price": trade_price, "qty": fill})
        if maker["left"] == 0:
            opposite.pop(0)
    return fills


def h_cancel(chain, tx):
    dex = chain.state["dex"]
    order = dex["orders"].get(tx["payload"].get("oid"))
    if order is None or order["left"] <= 0:
        raise ValueError("no such open order")
    if order["owner"] != tx["from"]:
        raise ValueError("not your order")
    base, quote = _split(chain, order["pair"])
    if order["side"] == "buy":
        _credit(chain, quote, order["owner"], order["price"] * order["left"])
        _book(chain, order["pair"])["bids"].remove(order)
    else:
        _credit(chain, base, order["owner"], order["left"] * _unit(base))
        _book(chain, order["pair"])["asks"].remove(order)
    refunded = order["left"]
    order["left"] = 0
    return {"cancelled": order["oid"], "refunded_units": refunded}


# ------------------------------------------------------------------ views
def book_view(chain, pair: str, depth: int = 5) -> dict:
    book = chain.state["dex"]["books"].get(pair, {"bids": [], "asks": []})
    row = lambda o: {"price": o["price"], "qty": o["left"]}
    return {"bids": [row(o) for o in book["bids"][:depth]],
            "asks": [row(o) for o in book["asks"][:depth]]}


def volume_24h(chain, pair: str) -> int:
    now = time.time()
    return sum(t["price"] * t["qty"] for t in chain.state["dex"]["trades"]
               if t["pair"] == pair and now - t["ts"] <= 86400)


# ------------------------------------------------------------ market sim
def sim_market(net, days: int = 30) -> dict:
    """N days of exchange life. Primary flows (deposits/redemptions at the
    AP) drive supply exactly like USDT; traders cross orders for volume."""
    import network
    import issuance
    chain = net["chain"]
    rng = random.Random(42)
    ap = "exchange_a"
    series = []
    redemption_bucket = 0
    supply_start = chain.state["supply"]["SINR"]
    minted_total = burned_total = 0
    trades_before = len(chain.state["dex"]["trades"])

    for day in range(1, days + 1):
        # demand wave: inflows early, outflows late in the cycle
        net_flow_rs = int(2_50_000 * math.sin(day / 4.5)
                          + rng.gauss(50_000, 1_20_000))
        if net_flow_rs > 0:
            paise = net_flow_rs * 100
            network.send(net, "sinr_issuer", "fiat_deposit",
                         {"ap": network.addr(net, ap), "amount": paise})
            network.attest_reserve(net)
            r = network.send(net, ap, "ap_issue", {"amount": paise})
            if r.get("ok"):
                minted_total += paise
        else:
            redemption_bucket += -net_flow_rs * 100
            if redemption_bucket >= issuance.MIN_REDEEM:
                have = bal(chain, "SINR", network.addr(net, ap))
                ask = min(redemption_bucket, have)
                if ask >= issuance.MIN_REDEEM:
                    r = network.send(net, ap, "ap_redeem", {"amount": ask})
                    if r.get("ok"):
                        burned_total += ask
                        redemption_bucket = 0

        # secondary trading: ravi bids, priya asks around Rs 2.00
        bid = 200 + rng.randint(-2, 3)
        ask_px = 200 + rng.randint(-3, 2)
        qty_b = rng.randint(300, 1200)
        qty_s = rng.randint(300, 1200)
        network.send(net, "trader_ravi", "order_place",
                     {"pair": "SAATHI/SINR", "side": "buy",
                      "price": bid, "qty": qty_b})
        network.send(net, "trader_priya", "order_place",
                     {"pair": "SAATHI/SINR", "side": "sell",
                      "price": ask_px, "qty": qty_s})

        series.append({
            "day": day,
            "net_flow_rs": net_flow_rs,
            "supply": chain.state["supply"]["SINR"],
            "regime": chain.state["issuance"]["regime"],
        })

    dex_trades = chain.state["dex"]["trades"][trades_before:]
    dex_volume = sum(t["price"] * t["qty"] for t in dex_trades)
    summary = {
        "days": days,
        "supply_start": supply_start,
        "supply_end": chain.state["supply"]["SINR"],
        "minted": minted_total,
        "burned": burned_total,
        "burn_ratio": round(burned_total / minted_total, 3) if minted_total else None,
        "dex_trades": len(dex_trades),
        "dex_volume_sinr": dex_volume,
        "final_regime": chain.state["issuance"]["regime"],
    }
    chain.state["market_sim"] = {"series": series, "summary": summary}
    return summary
