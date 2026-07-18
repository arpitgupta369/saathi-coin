"""Network bootstrap for SAATHI Chain — genesis, named wallets, demo story.

build_network() gives you a running chain with every module wired and the
cast of Society Saathi characters funded. run_demo() plays the end-to-end
story used by the console and the tests.
"""

from __future__ import annotations

import time

from chain import Chain, Wallet
import tokens
import oracle
import fraud
import crowdsale
import issuance
import exchange

RS = 100  # paise per rupee

NAMED = [
    "treasury", "team", "ecosystem", "insurance", "sale",
    "sinr_issuer", "kyc_registrar", "fraud_ops",
    "oracle_op1", "oracle_op2", "oracle_op3",
    "committee", "resident_asha", "resident_vikram", "resident_meena",
    "investor", "vendor_electric", "scammer", "mule_1", "mule_2",
    "exchange_a", "trader_ravi", "trader_priya",
]


def send(net, name: str, tx_type: str, payload: dict) -> dict:
    """Sign with a chain-derived nonce so server wallets never desync."""
    chain, w = net["chain"], net["wallets"][name]
    expected = chain.nonces.get(w.address, 0)
    pending = sum(1 for t in chain.mempool if t["from"] == w.address)
    tx = w.sign_tx(tx_type, payload, nonce=expected + pending)
    return chain.exec(tx)


def addr(net, name: str) -> str:
    return net["wallets"][name].address


def build_network() -> dict:
    chain = Chain()
    wallets = {n: Wallet() for n in NAMED}
    net = {"chain": chain, "wallets": wallets, "log": []}

    roles = {
        "treasury": wallets["treasury"].address,
        "team": wallets["team"].address,
        "ecosystem": wallets["ecosystem"].address,
        "insurance": wallets["insurance"].address,
        "sale": wallets["sale"].address,
        "sinr_issuer": wallets["sinr_issuer"].address,
        "kyc_registrar": wallets["kyc_registrar"].address,
    }
    tokens.init(chain, roles)
    oracle.init(chain, admin=wallets["treasury"].address)
    fraud.init(chain, ops=wallets["fraud_ops"].address)
    crowdsale.init(chain)
    issuance.init(chain, bank_paise=5_00_00_000 * RS)  # Rs 5 crore pre-funded
    exchange.init(chain)

    # oracle network: 3 operators, quorum feeds
    for op in ("oracle_op1", "oracle_op2", "oracle_op3"):
        send(net, "treasury", "oracle_add_operator", {"addr": addr(net, op)})
    for feed in ("POR:SINR", "FX:USDINR", "NAV:SOLAR-A"):
        send(net, "treasury", "oracle_create_feed", {"feed_id": feed, "min_reporters": 2})

    # reserve attestation reads the omnibus bank ledger (Rs 5 crore at boot)
    attest_reserve(net)
    report_feed(net, "FX:USDINR", 84 * RS)
    report_feed(net, "NAV:SOLAR-A", 500 * RS)  # Rs 500 per solar unit

    # KYC passports
    for name in ("committee", "resident_asha", "resident_vikram", "resident_meena",
                 "investor", "vendor_electric", "treasury", "insurance", "scammer",
                 "mule_1", "mule_2", "exchange_a", "trader_ravi", "trader_priya"):
        send(net, "kyc_registrar", "kyc_set", {"addr": addr(net, name), "level": 1})
    send(net, "kyc_registrar", "kyc_set", {"addr": addr(net, "committee"), "level": 2})

    # SINR working balances (all reserve-backed)
    for name, rupees in [("committee", 200_000), ("resident_asha", 60_000),
                         ("resident_vikram", 60_000), ("resident_meena", 60_000),
                         ("investor", 2_500_000), ("insurance", 500_000),
                         ("treasury", 300_000), ("scammer", 400_000),
                         ("mule_1", 5_000), ("mule_2", 5_000)]:
        send(net, "sinr_issuer", "mint_sinr", {"to": addr(net, name), "amount": rupees * RS})

    # validators: ecosystem + treasury stake SAATHI
    send(net, "ecosystem", "stake", {"amount": 2_000_000 * 100})
    send(net, "treasury", "stake", {"amount": 1_000_000 * 100})

    # exchange listing: register the venue as an authorized participant,
    # wire in Rs 20 lakh, issue SINR 1:1, seed the traders
    send(net, "sinr_issuer", "ap_add",
         {"addr": addr(net, "exchange_a"), "name": "Exchange A"})
    send(net, "sinr_issuer", "fiat_deposit",
         {"ap": addr(net, "exchange_a"), "amount": 20_00_000 * RS})
    attest_reserve(net)
    send(net, "exchange_a", "ap_issue", {"amount": 20_00_000 * RS})
    for trader in ("trader_ravi", "trader_priya"):
        send(net, "ecosystem", "transfer",
             {"token": "SAATHI", "to": addr(net, trader), "amount": 100_000 * 100})
        send(net, "exchange_a", "transfer",
             {"token": "SINR", "to": addr(net, trader), "amount": 3_00_000 * RS})
    return net


def report_feed(net, feed_id: str, value: int) -> None:
    for op in ("oracle_op1", "oracle_op2", "oracle_op3"):
        send(net, op, "oracle_report", {"feed_id": feed_id, "value": value})


def attest_reserve(net) -> None:
    """Oracle operators attest whatever the omnibus bank ledger holds."""
    report_feed(net, "POR:SINR", net["chain"].state["issuance"]["bank"])


def log(net, actor: str, action: str, result: dict) -> dict:
    entry = {"ts": time.time(), "actor": actor, "action": action,
             "ok": result.get("ok", False),
             "detail": result.get("result") or result.get("err")}
    net["log"].append(entry)
    return entry


# ------------------------------------------------------------------ story
def run_demo(net) -> list:
    """The full Society Saathi story, in order. Returns the action log."""
    L = lambda actor, action, res: log(net, actor, action, res)

    # 1. residents pay monthly maintenance in SINR
    for r in ("resident_asha", "resident_vikram", "resident_meena"):
        L(r, "pay maintenance Rs 3,500",
          send(net, r, "transfer",
               {"token": "SINR", "to": addr(net, "committee"), "amount": 3500 * RS}))

    # 2. committee pays the electrician vendor
    L("committee", "pay vendor Rs 12,000",
      send(net, "committee", "transfer",
           {"token": "SINR", "to": addr(net, "vendor_electric"), "amount": 12000 * RS}))

    # 3. committee tokenizes the solar roof project: 10,000 units @ Rs 500
    L("committee", "tokenize SOLAR-A (10,000 units)",
      send(net, "committee", "rwa_create",
           {"asset_id": "SOLAR-A", "name": "Solar roof phase A",
            "society": "Green Palm CHS", "total_units": 10_000,
            "nav_feed": "NAV:SOLAR-A", "doc_hash": "0xsolardeed"}))
    for buyer in ("investor", "resident_asha"):
        L("committee", f"allowlist {buyer}",
          send(net, "committee", "allowlist_add",
               {"asset_id": "SOLAR-A", "addr": addr(net, buyer)}))

    # 4. the raise: investor buys 2,000 units, Asha buys 40
    L("investor", "buy 2,000 SOLAR-A units (Rs 10,00,000 raise)",
      send(net, "investor", "rwa_buy", {"asset_id": "SOLAR-A", "units": 2_000}))
    L("resident_asha", "buy 40 SOLAR-A units",
      send(net, "resident_asha", "rwa_buy", {"asset_id": "SOLAR-A", "units": 40}))

    # 5. NAV ATM: insurance funds the exit pool; Asha exits 20 units instantly
    L("insurance", "fund NAV ATM with Rs 3,00,000",
      send(net, "insurance", "atm_fund", {"amount": 300_000 * RS}))
    L("resident_asha", "instant exit: 20 units via NAV ATM",
      send(net, "resident_asha", "atm_swap", {"asset_id": "SOLAR-A", "units": 20}))
    L("committee", "Monday settle: redeem ATM inventory",
      send(net, "committee", "atm_settle", {"asset_id": "SOLAR-A"}))

    # 6. app fundraising: seed round, investor buys vested SAATHI
    L("treasury", "open seed round (SAATHI @ Rs 2, 5M cap)",
      send(net, "treasury", "sale_open",
           {"round_id": "seed", "price_paise": 2 * RS,
            "cap_saathi_centi": 5_000_000 * 100,
            "cliff_s": 0.0, "vest_s": 0.5}))
    L("investor", "buy Rs 4,00,000 of SAATHI in seed round",
      send(net, "investor", "sale_buy", {"round_id": "seed", "spend_sinr": 400_000 * RS}))
    time.sleep(0.6)  # let the demo vesting window elapse
    L("investor", "claim vested SAATHI",
      send(net, "investor", "sale_claim", {"round_id": "seed"}))

    # 7. fraud story: scammer structures cash through mules and loops it back
    for i in range(3):
        L("scammer", f"structuring transfer #{i + 1} (Rs 49,000)",
          send(net, "scammer", "transfer",
               {"token": "SINR", "to": addr(net, "mule_1"), "amount": 49_000 * RS}))
    L("mule_1", "layer to mule_2",
      send(net, "mule_1", "transfer",
           {"token": "SINR", "to": addr(net, "mule_2"), "amount": 40_000 * RS}))
    L("mule_2", "loop back to scammer",
      send(net, "mule_2", "transfer",
           {"token": "SINR", "to": addr(net, "scammer"), "amount": 35_000 * RS}))
    L("fraud_ops", "blacklist the scammer",
      send(net, "fraud_ops", "fraud_blacklist", {"addr": addr(net, "scammer")}))
    L("scammer", "scammer tries again (should be blocked)",
      send(net, "scammer", "transfer",
           {"token": "SINR", "to": addr(net, "mule_1"), "amount": 1_000 * RS}))
    return net["log"]


def bench(net, n: int = 2000) -> dict:
    """Raw throughput: n signed transfers, batched into blocks."""
    chain = net["chain"]
    a, b = net["wallets"]["treasury"], net["wallets"]["ecosystem"]
    send(net, "sinr_issuer", "mint_sinr", {"to": a.address, "amount": n * 200})
    txs = []
    base = chain.nonces.get(a.address, 0)
    for i in range(n):
        txs.append(a.sign_tx("transfer",
                             {"token": "SINR", "to": b.address, "amount": 100},
                             nonce=base + i))
    t0 = time.perf_counter()
    for tx in txs:
        chain.submit(tx)
    while chain.mempool:
        chain.produce_block()
    dt = time.perf_counter() - t0
    ok = sum(1 for tx in txs if chain.receipts.get(tx["hash"], {}).get("ok"))
    return {"txs": n, "ok": ok, "seconds": round(dt, 3), "tps": int(n / dt)}
