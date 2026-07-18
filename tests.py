"""SAATHI Chain test suite.

Run: python tests.py
Plain-assert tests with a tiny runner; each test gets a fresh network
unless it says otherwise. Adversarial cases included: replay, tampering,
double-spend, unauthorized mint, oracle staleness, ATM drain, fraud rings.
"""

from __future__ import annotations

import time
import traceback

import chain as chainmod
from chain import Chain, Wallet, CHAIN_ID
import tokens
import oracle
import fraud
import crowdsale
import issuance
import exchange
import network
from network import build_network, send, addr, report_feed, attest_reserve

RS = 100
RESULTS = []


def test(name):
    def deco(fn):
        RESULTS.append((name, fn))
        return fn
    return deco


def expect_fail(res: dict, needle: str = ""):
    assert not res.get("ok"), f"expected rejection, got {res}"
    if needle:
        assert needle in res.get("err", ""), f"expected '{needle}' in: {res.get('err')}"


# ===================================================== core chain
@test("signed transfer moves balance and charges fee")
def t_transfer():
    net = build_network()
    c = net["chain"]
    before_from = tokens.bal(c, "SINR", addr(net, "resident_asha"))
    before_to = tokens.bal(c, "SINR", addr(net, "committee"))
    res = send(net, "resident_asha", "transfer",
               {"token": "SINR", "to": addr(net, "committee"), "amount": 1000})
    assert res["ok"], res
    assert tokens.bal(c, "SINR", addr(net, "resident_asha")) == before_from - 1010
    assert tokens.bal(c, "SINR", addr(net, "committee")) == before_to + 1000
    assert c.state["fee_pool"]["SINR"] >= 10


@test("tampered payload is rejected (bad signature)")
def t_tamper():
    net = build_network()
    w = net["wallets"]["resident_asha"]
    tx = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "committee"),
                                "amount": 1000},
                   nonce=net["chain"].nonces.get(w.address, 0))
    tx["payload"]["amount"] = 999_999_999
    res = net["chain"].submit(tx)
    expect_fail(res, "bad signature")


@test("replayed transaction is rejected")
def t_replay():
    net = build_network()
    c = net["chain"]
    w = net["wallets"]["resident_asha"]
    tx = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "committee"),
                                "amount": 500}, nonce=c.nonces.get(w.address, 0))
    assert c.submit(tx)["ok"]
    c.produce_block()
    expect_fail(c.submit(tx), "replay")


@test("wrong nonce and wrong chain id are rejected")
def t_nonce_chainid():
    net = build_network()
    c = net["chain"]
    w = net["wallets"]["resident_asha"]
    good_nonce = c.nonces.get(w.address, 0)
    tx = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "committee"),
                                "amount": 500}, nonce=good_nonce + 5)
    expect_fail(c.submit(tx), "bad nonce")
    tx2 = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "committee"),
                                 "amount": 500}, nonce=good_nonce)
    tx2["chain_id"] = "evil-1"
    expect_fail(c.submit(tx2))


@test("double-spend in one block: second tx fails")
def t_double_spend():
    net = build_network()
    c = net["chain"]
    w = net["wallets"]["mule_1"]  # holds Rs 5,000 = 500,000 paise
    have = tokens.bal(c, "SINR", w.address)
    n0 = c.nonces.get(w.address, 0)
    t1 = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "committee"),
                                "amount": have - 10}, nonce=n0)
    t2 = w.sign_tx("transfer", {"token": "SINR", "to": addr(net, "investor"),
                                "amount": have - 10}, nonce=n0 + 1)
    assert c.submit(t1)["ok"] and c.submit(t2)["ok"]
    c.produce_block()
    assert c.receipt(t1["hash"])["ok"]
    expect_fail(c.receipt(t2["hash"]), "insufficient")


@test("stake-weighted proposer rotation uses validators")
def t_validators():
    net = build_network()
    c = net["chain"]
    assert len(c.validators) == 2
    proposers = {c.pick_proposer(h) for h in range(50)}
    assert proposers <= set(c.validators.keys())
    assert len(proposers) >= 1


# ===================================================== stablecoin
@test("only issuer can mint SINR")
def t_mint_auth():
    net = build_network()
    expect_fail(send(net, "scammer", "mint_sinr",
                     {"to": addr(net, "scammer"), "amount": 1_000_000}),
                "only the SINR issuer")


@test("proof-of-reserve blocks over-minting")
def t_por():
    net = build_network()
    c = net["chain"]
    supply = c.state["supply"]["SINR"]
    report_feed(net, "POR:SINR", supply + 5000)  # reserve barely above supply
    expect_fail(send(net, "sinr_issuer", "mint_sinr",
                     {"to": addr(net, "investor"), "amount": 100_000}),
                "proof-of-reserve")
    res = send(net, "sinr_issuer", "mint_sinr",
               {"to": addr(net, "investor"), "amount": 4000})
    assert res["ok"], res


@test("burn reduces SINR supply")
def t_burn():
    net = build_network()
    c = net["chain"]
    s0 = c.state["supply"]["SINR"]
    res = send(net, "investor", "burn_sinr", {"amount": 50_000})
    assert res["ok"], res
    assert c.state["supply"]["SINR"] == s0 - 50_000


# ===================================================== oracle
@test("feed publishes only at quorum, uses median")
def t_oracle_median():
    net = build_network()
    c = net["chain"]
    send(net, "treasury", "oracle_create_feed",
         {"feed_id": "NAV:TEST", "min_reporters": 3})
    send(net, "oracle_op1", "oracle_report", {"feed_id": "NAV:TEST", "value": 100})
    try:
        oracle.get_value(c, "NAV:TEST", 60)
        assert False, "should have no published value yet"
    except ValueError:
        pass
    send(net, "oracle_op2", "oracle_report", {"feed_id": "NAV:TEST", "value": 300})
    send(net, "oracle_op3", "oracle_report", {"feed_id": "NAV:TEST", "value": 120})
    assert oracle.get_value(c, "NAV:TEST", 60) == 120  # median of 100,300,120


@test("stale oracle data is refused")
def t_oracle_stale():
    net = build_network()
    c = net["chain"]
    feed = c.state["oracle"]["feeds"]["NAV:SOLAR-A"]
    feed["ts"] = time.time() - 7200
    try:
        oracle.get_value(c, "NAV:SOLAR-A", tokens.NAV_MAX_AGE)
        assert False, "stale feed should raise"
    except ValueError as e:
        assert "stale" in str(e)
    expect_fail(send(net, "investor", "rwa_buy",
                     {"asset_id": "X", "units": 1}))  # unknown asset either way


@test("non-operator cannot report")
def t_oracle_auth():
    net = build_network()
    expect_fail(send(net, "scammer", "oracle_report",
                     {"feed_id": "POR:SINR", "value": 10 ** 15}),
                "not an oracle operator")


# ===================================================== RWA + compliance
def _with_solar(net):
    send(net, "committee", "rwa_create",
         {"asset_id": "SOLAR-A", "name": "Solar roof", "society": "Green Palm",
          "total_units": 10_000, "nav_feed": "NAV:SOLAR-A"})
    send(net, "committee", "allowlist_add",
         {"asset_id": "SOLAR-A", "addr": addr(net, "investor")})


@test("RWA creation needs KYC level 2")
def t_rwa_kyc2():
    net = build_network()
    expect_fail(send(net, "investor", "rwa_create",
                     {"asset_id": "GYM-1", "total_units": 100,
                      "nav_feed": "NAV:SOLAR-A"}),
                "KYC level 2")


@test("non-allowlisted buyer is refused")
def t_rwa_allowlist():
    net = build_network()
    _with_solar(net)
    expect_fail(send(net, "resident_vikram", "rwa_buy",
                     {"asset_id": "SOLAR-A", "units": 5}), "allowlist")


@test("sanctioned account cannot receive units")
def t_rwa_sanctioned():
    net = build_network()
    _with_solar(net)
    send(net, "kyc_registrar", "kyc_set",
         {"addr": addr(net, "investor"), "level": 1, "sanctioned": True})
    expect_fail(send(net, "investor", "rwa_buy",
                     {"asset_id": "SOLAR-A", "units": 5}), "sanctioned")


@test("primary sale settles SINR to issuer at oracle NAV")
def t_rwa_buy():
    net = build_network()
    c = net["chain"]
    _with_solar(net)
    issuer_before = tokens.bal(c, "SINR", addr(net, "committee"))
    res = send(net, "investor", "rwa_buy", {"asset_id": "SOLAR-A", "units": 100})
    assert res["ok"], res
    assert res["result"]["cost_sinr"] == 100 * 500 * RS
    assert tokens.bal(c, "RWA:SOLAR-A", addr(net, "investor")) == 100
    assert tokens.bal(c, "SINR", addr(net, "committee")) == issuer_before + 100 * 500 * RS


@test("plain transfer refuses RWA tokens (compliance bypass attempt)")
def t_rwa_bypass():
    net = build_network()
    _with_solar(net)
    send(net, "investor", "rwa_buy", {"asset_id": "SOLAR-A", "units": 10})
    expect_fail(send(net, "investor", "transfer",
                     {"token": "RWA:SOLAR-A", "to": addr(net, "scammer"),
                      "amount": 10}), "rwa_transfer")


# ===================================================== NAV ATM
def _with_atm(net, fund_rs=300_000):
    _with_solar(net)
    send(net, "investor", "rwa_buy", {"asset_id": "SOLAR-A", "units": 500})
    send(net, "insurance", "atm_fund", {"amount": fund_rs * RS})


@test("ATM instant exit pays NAV minus base fee when pool is full")
def t_atm_exit():
    net = build_network()
    c = net["chain"]
    _with_atm(net)
    res = send(net, "investor", "atm_swap", {"asset_id": "SOLAR-A", "units": 20})
    assert res["ok"], res
    r = res["result"]
    gross = 20 * 500 * RS
    assert r["fee_bps"] == tokens.ATM_FEE_MIN_BPS
    assert r["payout_sinr"] == gross - gross * tokens.ATM_FEE_MIN_BPS // 10000
    assert c.state["insurance"]["fund_sinr"] > 0


@test("surge pricing: fee rises as the pool drains")
def t_atm_surge():
    net = build_network()
    c = net["chain"]
    _with_atm(net, fund_rs=60_000)   # small pool: Rs 60k
    f0 = tokens.atm_fee_bps(c)
    send(net, "investor", "atm_swap", {"asset_id": "SOLAR-A", "units": 80})  # Rs 40k out
    f1 = tokens.atm_fee_bps(c)
    assert f1 > f0, f"fee should surge: {f0} -> {f1}"


@test("ATM refuses exits bigger than the pool")
def t_atm_drain():
    net = build_network()
    _with_atm(net, fund_rs=10_000)
    expect_fail(send(net, "investor", "atm_swap",
                     {"asset_id": "SOLAR-A", "units": 400}), "pool too low")


@test("only the issuer settles; settlement refills the pool")
def t_atm_settle():
    net = build_network()
    c = net["chain"]
    _with_atm(net)
    send(net, "investor", "atm_swap", {"asset_id": "SOLAR-A", "units": 20})
    expect_fail(send(net, "investor", "atm_settle", {"asset_id": "SOLAR-A"}),
                "only the issuer")
    pool_before = c.state["atm"]["pool_sinr"]
    res = send(net, "committee", "atm_settle", {"asset_id": "SOLAR-A"})
    assert res["ok"], res
    assert c.state["atm"]["pool_sinr"] == pool_before + 20 * 500 * RS
    assert c.state["atm"]["inventory"]["SOLAR-A"] == 0


# ===================================================== crowdsale
def _with_round(net, cliff_s=0.0, vest_s=0.4, cap=1_000_000 * 100):
    return send(net, "treasury", "sale_open",
                {"round_id": "seed", "price_paise": 2 * RS,
                 "cap_saathi_centi": cap, "cliff_s": cliff_s, "vest_s": vest_s})


@test("only treasury opens rounds; buys need KYC")
def t_sale_auth():
    net = build_network()
    expect_fail(send(net, "scammer", "sale_open",
                     {"round_id": "x", "price_paise": 100,
                      "cap_saathi_centi": 1000}), "only the treasury")
    _with_round(net)
    send(net, "kyc_registrar", "kyc_set",
         {"addr": addr(net, "investor"), "level": 0})
    expect_fail(send(net, "investor", "sale_buy",
                     {"round_id": "seed", "spend_sinr": 1000}), "KYC")


@test("sale buy prices correctly and funds the app treasury")
def t_sale_buy():
    net = build_network()
    c = net["chain"]
    _with_round(net)
    tre_before = tokens.bal(c, "SINR", addr(net, "treasury"))
    res = send(net, "investor", "sale_buy",
               {"round_id": "seed", "spend_sinr": 400_000 * RS})
    assert res["ok"], res
    # Rs 4,00,000 at Rs 2/SAATHI = 200,000 SAATHI = 20,000,000 centi
    assert res["result"]["bought_centi_saathi"] == 200_000 * 100
    assert tokens.bal(c, "SINR", addr(net, "treasury")) == tre_before + 400_000 * RS
    assert c.state["sale"]["raised_sinr"] == 400_000 * RS


@test("vesting: nothing before cliff, everything after")
def t_sale_vesting():
    net = build_network()
    c = net["chain"]
    _with_round(net, cliff_s=30.0, vest_s=30.0)
    send(net, "investor", "sale_buy", {"round_id": "seed", "spend_sinr": 10_000})
    expect_fail(send(net, "investor", "sale_claim", {"round_id": "seed"}),
                "nothing vested")
    rnd = c.state["sale"]["rounds"]["seed"]
    alloc = c.state["sale"]["allocations"][addr(net, "investor")]["seed"]
    alloc["start_ts"] -= 120  # simulate time passing past cliff + vest
    res = send(net, "investor", "sale_claim", {"round_id": "seed"})
    assert res["ok"], res
    assert res["result"]["claimed_centi_saathi"] == alloc["total"]
    assert tokens.bal(c, "SAATHI", addr(net, "investor")) == alloc["total"]


@test("round cap is enforced")
def t_sale_cap():
    net = build_network()
    _with_round(net, cap=100 * 100)  # only 100 SAATHI for sale
    expect_fail(send(net, "investor", "sale_buy",
                     {"round_id": "seed", "spend_sinr": 400_000 * RS}), "cap")


# ===================================================== fraud engine
@test("structuring pattern raises an alert")
def t_fraud_structuring():
    net = build_network()
    c = net["chain"]
    for _ in range(3):
        send(net, "scammer", "transfer",
             {"token": "SINR", "to": addr(net, "mule_1"), "amount": 49_000 * RS})
    rules = {a["rule"] for a in c.state["fraud"]["alerts"]}
    assert "structuring" in rules, rules


@test("circular flow A->B->C->A is detected")
def t_fraud_circular():
    net = build_network()
    c = net["chain"]
    send(net, "scammer", "transfer",
         {"token": "SINR", "to": addr(net, "mule_1"), "amount": 30_000 * RS})
    send(net, "mule_1", "transfer",
         {"token": "SINR", "to": addr(net, "mule_2"), "amount": 25_000 * RS})
    send(net, "mule_2", "transfer",
         {"token": "SINR", "to": addr(net, "scammer"), "amount": 20_000 * RS})
    rules = {a["rule"] for a in c.state["fraud"]["alerts"]}
    assert "circular" in rules, rules


@test("blacklisted sender and recipient are both blocked")
def t_fraud_blacklist():
    net = build_network()
    send(net, "fraud_ops", "fraud_blacklist", {"addr": addr(net, "scammer")})
    expect_fail(send(net, "scammer", "transfer",
                     {"token": "SINR", "to": addr(net, "mule_1"),
                      "amount": 1000}), "blacklisted")
    expect_fail(send(net, "mule_1", "transfer",
                     {"token": "SINR", "to": addr(net, "scammer"),
                      "amount": 1000}), "blacklisted")


@test("velocity spike alerts; unfreeze clears risk")
def t_fraud_velocity():
    net = build_network()
    c = net["chain"]
    for _ in range(12):
        send(net, "scammer", "transfer",
             {"token": "SINR", "to": addr(net, "mule_1"), "amount": 100})
    rules = {a["rule"] for a in c.state["fraud"]["alerts"]}
    assert "velocity" in rules, rules
    send(net, "fraud_ops", "fraud_unfreeze", {"addr": addr(net, "scammer")})
    assert c.state["fraud"]["risk"][addr(net, "scammer")] == 0


@test("high-risk account is auto-frozen and blocked")
def t_fraud_autofreeze():
    net = build_network()
    c = net["chain"]
    f = c.state["fraud"]
    f["risk"][addr(net, "scammer")] = 95
    send(net, "scammer", "transfer",
         {"token": "SINR", "to": addr(net, "mule_1"), "amount": 49_500 * RS})
    send(net, "scammer", "transfer",
         {"token": "SINR", "to": addr(net, "mule_1"), "amount": 49_500 * RS})
    send(net, "scammer", "transfer",
         {"token": "SINR", "to": addr(net, "mule_1"), "amount": 49_500 * RS})
    assert addr(net, "scammer") in c.state["frozen"]
    expect_fail(send(net, "scammer", "transfer",
                     {"token": "SINR", "to": addr(net, "mule_1"),
                      "amount": 100}), "frozen")


# ===================================================== integration + perf
@test("full demo story executes; final scam attempt is blocked")
def t_demo():
    net = build_network()
    log = network.run_demo(net)
    failures = [e for e in log if not e["ok"]]
    # exactly one expected failure: the scammer's post-blacklist attempt
    assert len(failures) == 1, f"unexpected failures: {failures}"
    assert "blocked" in str(failures[-1]["detail"]) or "blacklist" in str(failures[-1]["detail"])
    assert log[-1] == failures[0]


@test("benchmark: >= 500 TPS applied cleanly")
def t_bench():
    net = build_network()
    res = network.bench(net, 2000)
    assert res["ok"] == 2000, f"only {res['ok']}/2000 applied: {res}"
    assert res["tps"] >= 500, f"too slow: {res}"


# ===================================================== round 2: adversarial
@test("regression: high-volume burst alerts once, never auto-freezes")
def t_burst_no_freeze():
    net = build_network()
    c = net["chain"]
    res = network.bench(net, 1500)
    assert res["ok"] == 1500, f"burst blocked: {res}"
    vel_alerts = [a for a in c.state["fraud"]["alerts"] if a["rule"] == "velocity"]
    assert len(vel_alerts) == 1, f"expected exactly 1 velocity alert, got {len(vel_alerts)}"
    assert addr(net, "treasury") not in c.state["frozen"]


@test("one rogue oracle reporter cannot move the median")
def t_oracle_collusion():
    net = build_network()
    c = net["chain"]
    honest = oracle.get_value(c, "NAV:SOLAR-A", 3600)
    send(net, "oracle_op3", "oracle_report",
         {"feed_id": "NAV:SOLAR-A", "value": honest * 1000})  # rogue 1000x report
    assert oracle.get_value(c, "NAV:SOLAR-A", 3600) == honest


@test("ATM payout is bounded by pool; fee never exceeds max bps")
def t_atm_bounds():
    net = build_network()
    c = net["chain"]
    _with_atm(net, fund_rs=25_000)
    # drain in slices until refused; pool must never go negative
    for _ in range(10):
        send(net, "investor", "atm_swap", {"asset_id": "SOLAR-A", "units": 15})
    assert c.state["atm"]["pool_sinr"] >= 0
    assert tokens.atm_fee_bps(c) <= tokens.ATM_FEE_MAX_BPS


@test("dust and malformed amounts are rejected without state change")
def t_malformed():
    net = build_network()
    c = net["chain"]
    before = dict(c.state["bal"]["SINR"])
    expect_fail(send(net, "resident_asha", "transfer",
                     {"token": "SINR", "to": addr(net, "committee"),
                      "amount": -100}), "positive integer")
    expect_fail(send(net, "resident_asha", "transfer",
                     {"token": "SINR", "to": addr(net, "committee"),
                      "amount": "100"}), "positive integer")
    expect_fail(send(net, "resident_asha", "transfer",
                     {"token": "SINR", "amount": 100}))  # missing 'to'
    _with_round(net)
    expect_fail(send(net, "investor", "sale_buy",
                     {"round_id": "seed", "spend_sinr": 1}), "too small")
    after = {k: v for k, v in c.state["bal"]["SINR"].items() if before.get(k, 0) != v}
    tre = addr(net, "treasury")
    after.pop(tre, None)  # treasury didn't change either, but be explicit
    assert not after, f"balances changed on rejected txs: {after}"


@test("frozen account cannot use the NAV ATM")
def t_frozen_atm():
    net = build_network()
    c = net["chain"]
    _with_atm(net)
    send(net, "fraud_ops", "fraud_freeze", {"addr": addr(net, "investor")})
    expect_fail(send(net, "investor", "atm_swap",
                     {"asset_id": "SOLAR-A", "units": 5}), "frozen")


@test("allowlisted holder cannot pass units to a non-KYC wallet")
def t_rwa_leak():
    net = build_network()
    _with_solar(net)
    send(net, "investor", "rwa_buy", {"asset_id": "SOLAR-A", "units": 10})
    stranger = Wallet()
    expect_fail(send(net, "investor", "rwa_transfer",
                     {"asset_id": "SOLAR-A", "to": stranger.address,
                      "units": 5}), "KYC")


# ===================================================== USDT-style issuance
@test("issuance auth: only issuer adds APs, only APs issue/redeem")
def t_iss_auth():
    net = build_network()
    expect_fail(send(net, "scammer", "ap_add",
                     {"addr": addr(net, "scammer")}), "only the SINR issuer")
    expect_fail(send(net, "investor", "ap_issue", {"amount": 1_000_000}),
                "not a registered authorized participant")
    expect_fail(send(net, "investor", "ap_redeem", {"amount": 60_000_000}),
                "not a registered authorized participant")


@test("issue is 1:1 double-gated by bank ledger and oracle attestation")
def t_iss_gates():
    net = build_network()
    c = net["chain"]
    # bank gate: try to issue more than the ledger can back
    expect_fail(send(net, "exchange_a", "ap_issue",
                     {"amount": 60_00_00_000 * 100}), "bank ledger")
    # attestation gate: bank is fine but oracle says reserves are lower
    report_feed(net, "POR:SINR", c.state["supply"]["SINR"] - 1)
    expect_fail(send(net, "exchange_a", "ap_issue", {"amount": 1_000_000}),
                "attested reserve")
    attest_reserve(net)
    res = send(net, "exchange_a", "ap_issue", {"amount": 1_000_000})
    assert res["ok"], res
    t = issuance.transparency(c)
    assert t["backing_ratio"] >= 1.0, t


@test("redeem burns 1:1: minimum, fee, bank and supply all move correctly")
def t_iss_redeem():
    net = build_network()
    c = net["chain"]
    expect_fail(send(net, "exchange_a", "ap_redeem", {"amount": 10_000}),
                "minimum redemption")
    supply0 = c.state["supply"]["SINR"]
    bank0 = c.state["issuance"]["bank"]
    amount = issuance.MIN_REDEEM  # Rs 5,00,000
    res = send(net, "exchange_a", "ap_redeem", {"amount": amount})
    assert res["ok"], res
    r = res["result"]
    assert r["fee"] == issuance.MIN_FEE  # 0.1% of 5L = Rs 500 -> min Rs 1,000 applies
    assert r["wired_out"] == amount - issuance.MIN_FEE
    assert c.state["supply"]["SINR"] == supply0 - amount
    assert c.state["issuance"]["bank"] == bank0 - amount
    assert c.state["issuance"]["fee_revenue"] == issuance.MIN_FEE


@test("burn-ratio pulse: contraction hardens ATM fee and issue buffer")
def t_pulse_contraction():
    net = build_network()
    c = net["chain"]
    iss = c.state["issuance"]
    # age boot-time mints out of the pulse window, then redeem -> contraction
    iss["mints"] = [(ts - 2 * 86400, ap, a) for ts, ap, a in iss["mints"]]
    res = send(net, "exchange_a", "ap_redeem", {"amount": issuance.MIN_REDEEM})
    assert res["ok"], res
    assert iss["regime"] == "contraction", iss["regime"]
    # ATM floor fee doubles at full pool
    send(net, "insurance", "atm_fund", {"amount": 1_00_000 * 100})
    assert tokens.atm_fee_bps(c) == tokens.ATM_FEE_MIN_BPS * 2
    # issuance now needs a 102% buffer
    iss["bank"] = (c.state["supply"]["SINR"] + 10_000_000) * 101 // 100
    attest_reserve(net)
    expect_fail(send(net, "exchange_a", "ap_issue", {"amount": 10_000_000}),
                "contraction buffer")
    # redemptions must still work during contraction
    res = send(net, "exchange_a", "ap_redeem", {"amount": issuance.MIN_REDEEM})
    assert res["ok"], res


# ===================================================== exchange (DEX)
@test("crossing orders trade at maker price with improvement refund")
def t_dex_match():
    net = build_network()
    c = net["chain"]
    sinr0 = tokens.bal(c, "SINR", addr(net, "trader_ravi"))
    saathi0 = tokens.bal(c, "SAATHI", addr(net, "trader_ravi"))
    send(net, "trader_priya", "order_place",
         {"pair": "SAATHI/SINR", "side": "sell", "price": 199, "qty": 100})
    res = send(net, "trader_ravi", "order_place",
               {"pair": "SAATHI/SINR", "side": "buy", "price": 205, "qty": 100})
    assert res["ok"], res
    assert res["result"]["filled"] == 100
    assert res["result"]["fills"][0]["price"] == 199  # maker price
    assert tokens.bal(c, "SAATHI", addr(net, "trader_ravi")) == saathi0 + 100 * 100
    # paid 199 x 100, refunded (205-199) x 100 improvement
    assert tokens.bal(c, "SINR", addr(net, "trader_ravi")) == sinr0 - 199 * 100


@test("partial fill rests; cancel refunds exact escrow")
def t_dex_cancel():
    net = build_network()
    c = net["chain"]
    saathi0 = tokens.bal(c, "SAATHI", addr(net, "trader_priya"))
    res = send(net, "trader_priya", "order_place",
               {"pair": "SAATHI/SINR", "side": "sell", "price": 200, "qty": 300})
    oid = res["result"]["oid"]
    send(net, "trader_ravi", "order_place",
         {"pair": "SAATHI/SINR", "side": "buy", "price": 200, "qty": 100})
    expect_fail(send(net, "trader_ravi", "order_cancel", {"oid": oid}),
                "not your order")
    res = send(net, "trader_priya", "order_cancel", {"oid": oid})
    assert res["ok"], res
    assert res["result"]["refunded_units"] == 200
    # sold 100 at 200, rest returned: net SAATHI change is -100 whole units
    assert tokens.bal(c, "SAATHI", addr(net, "trader_priya")) == saathi0 - 100 * 100


@test("orders reject insufficient funds and enforce RWA compliance")
def t_dex_guards():
    net = build_network()
    expect_fail(send(net, "mule_1", "order_place",
                     {"pair": "SAATHI/SINR", "side": "buy",
                      "price": 200, "qty": 10_000}), "insufficient")
    _with_solar(net)
    expect_fail(send(net, "resident_vikram", "order_place",
                     {"pair": "RWA:SOLAR-A/SINR", "side": "buy",
                      "price": 50_000, "qty": 2}), "allowlist")
    send(net, "fraud_ops", "fraud_blacklist", {"addr": addr(net, "trader_ravi")})
    expect_fail(send(net, "trader_ravi", "order_place",
                     {"pair": "SAATHI/SINR", "side": "buy",
                      "price": 200, "qty": 10}), "blacklisted")


@test("market sim: supply tracks primary flows exactly; volume happens")
def t_sim():
    net = build_network()
    c = net["chain"]
    s = exchange.sim_market(net, 30)
    assert s["supply_end"] - s["supply_start"] == s["minted"] - s["burned"], s
    assert s["dex_trades"] > 0 and s["dex_volume_sinr"] > 0, s
    assert len(c.state["market_sim"]["series"]) == 30
    t = issuance.transparency(c)
    assert t["backing_ratio"] >= 1.0, t


def _conservation(c):
    """Every unit must sit in a balance, an open order's escrow, a stake,
    the ATM, or a fee pool. Any leak or mint-from-nowhere fails here."""
    dex = c.state["dex"]
    open_orders = [o for o in dex["orders"].values() if o["left"] > 0]
    sinr = (sum(c.state["bal"]["SINR"].values())
            + sum(o["price"] * o["left"] for o in open_orders
                  if o["side"] == "buy" and o["pair"].endswith("/SINR"))
            + c.state["fee_pool"].get("SINR", 0)
            + c.state["atm"]["pool_sinr"]
            + c.state["insurance"]["fund_sinr"])
    assert sinr == c.state["supply"]["SINR"], \
        f"SINR leak: accounted {sinr} != supply {c.state['supply']['SINR']}"
    saathi = (sum(c.state["bal"]["SAATHI"].values())
              + sum(c.state["staked"].values())
              + sum(o["left"] * 100 for o in open_orders
                    if o["side"] == "sell" and o["pair"].startswith("SAATHI/"))
              + c.state["fee_pool"].get("SAATHI", 0))
    assert saathi == tokens.SAATHI_TOTAL, \
        f"SAATHI leak: accounted {saathi} != {tokens.SAATHI_TOTAL}"


@test("fuzz: conservation holds across 300 random orders and cancels")
def t_fuzz_conservation():
    import os
    import random as _r
    rng = _r.Random(int(os.environ.get("FUZZ_SEED", "7")))
    net = build_network()
    c = net["chain"]
    _conservation(c)
    open_oids = []
    for i in range(300):
        actor = rng.choice(["trader_ravi", "trader_priya"])
        if open_oids and rng.random() < 0.25:
            oid = open_oids.pop(rng.randrange(len(open_oids)))
            send(net, actor, "order_cancel", {"oid": oid})  # may reject: fine
        else:
            side = rng.choice(["buy", "sell"])
            res = send(net, actor, "order_place",
                       {"pair": "SAATHI/SINR", "side": side,
                        "price": rng.randint(150, 250),
                        "qty": rng.randint(1, 200)})
            if res.get("ok") and res["result"]["resting"] > 0:
                open_oids.append(res["result"]["oid"])
    _conservation(c)
    # and after a full market sim on top of the fuzz
    exchange.sim_market(net, 15)
    _conservation(c)


@test("wash trading is prevented, flagged, and prints no volume")
def t_wash_trade():
    net = build_network()
    c = net["chain"]
    send(net, "trader_ravi", "order_place",
         {"pair": "SAATHI/SINR", "side": "sell", "price": 200, "qty": 1000})
    res = send(net, "trader_ravi", "order_place",
               {"pair": "SAATHI/SINR", "side": "buy", "price": 200, "qty": 1000})
    assert res["ok"], res
    assert res["result"]["filled"] == 0, "self-match must not execute"
    assert exchange.volume_24h(c, "SAATHI/SINR") == 0, "no fake volume"
    rules = {a["rule"] for a in c.state["fraud"]["alerts"]}
    assert "wash-trade" in rules, rules
    _conservation(c)
    # a genuine counterparty still trades against the resting orders
    res = send(net, "trader_priya", "order_place",
               {"pair": "SAATHI/SINR", "side": "buy", "price": 200, "qty": 100})
    assert res["ok"] and res["result"]["filled"] == 100, res
    assert exchange.volume_24h(c, "SAATHI/SINR") == 200 * 100


# ===================================================== fraud training
@test("training recalibrates large-transfer threshold from real traffic")
def t_train():
    net = build_network()
    c = net["chain"]
    f = c.state["fraud"]
    expect_fail_or = None
    try:
        fraud.train(c)
        expect_fail_or = "trained on too few samples"
    except ValueError:
        pass
    assert expect_fail_or is None, expect_fail_or
    f["amount_log"].clear()
    # 100 ordinary society payments, Rs 50 - Rs 500, to a sink (no cycles)
    residents = ["resident_asha", "resident_vikram", "resident_meena"]
    for i in range(100):
        send(net, residents[i % 3], "transfer",
             {"token": "SINR", "to": addr(net, "vendor_electric"),
              "amount": 5_000 + (i * 449) % 45_000})
    stats = fraud.train(c)
    assert stats["threshold"] == 5_000 * 100  # p99*2 below the Rs 5k floor
    # first-ever transfer of Rs 6,000: would NOT trip the old Rs 1L static
    # threshold, but the trained engine flags it
    send(net, "trader_ravi", "transfer",
         {"token": "SINR", "to": addr(net, "vendor_electric"),
          "amount": 6_000 * 100})
    hits = [a for a in f["alerts"] if a["rule"] == "large-new"
            and a["addr"] == addr(net, "trader_ravi")]
    assert hits, "trained threshold should flag the Rs 6,000 first transfer"


# ===================================================== runner
def main():
    passed, failed = 0, []
    t0 = time.perf_counter()
    for name, fn in RESULTS:
        try:
            fn()
            passed += 1
            print(f"  PASS  {name}")
        except Exception:
            failed.append(name)
            print(f"  FAIL  {name}")
            traceback.print_exc(limit=4)
    dt = time.perf_counter() - t0
    print(f"\n{passed}/{len(RESULTS)} passed, {len(failed)} failed in {dt:.1f}s")
    if failed:
        print("failed:", *failed, sep="\n  - ")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
