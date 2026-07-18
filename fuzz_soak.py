"""Long-running fuzz soak for the SAATHI suite.

Sweeps thousands of fresh seeds through two fuzzers:
  proto - prototype order-book + market-sim conservation invariant
  evm   - Solidity contract differential model (contract vs mirror)

Reuses one compiled contract set and one Anvil node across all EVM seeds
(no per-seed restart). Exits IMMEDIATELY and non-zero on the first seed
that breaks an invariant, printing the seed and enough detail to
reproduce with:  FUZZ_SEED=<seed> python tests.py   (or evm/test_evm.py)

Otherwise runs to completion and exits 0.

Usage: python fuzz_soak.py [proto_seeds] [evm_seeds]   (defaults 10000 2000)
Progress + verdict lines are flushed to stdout for live monitoring.
"""

from __future__ import annotations

import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "evm"))


def out(line: str) -> None:
    print(line, flush=True)


# ------------------------------------------------------------- prototype
def soak_proto(n_seeds: int) -> bool:
    import network
    import exchange
    import tests  # reuse the exact conservation invariant, no drift

    t0 = time.perf_counter()
    for i in range(n_seeds):
        seed = 100_000 + i
        rng = random.Random(seed)
        try:
            net = network.build_network()
            c = net["chain"]
            open_oids = []
            for _ in range(300):
                actor = rng.choice(["trader_ravi", "trader_priya"])
                if open_oids and rng.random() < 0.25:
                    oid = open_oids.pop(rng.randrange(len(open_oids)))
                    network.send(net, actor, "order_cancel", {"oid": oid})
                else:
                    res = network.send(net, actor, "order_place", {
                        "pair": "SAATHI/SINR",
                        "side": rng.choice(["buy", "sell"]),
                        "price": rng.randint(150, 250),
                        "qty": rng.randint(1, 200)})
                    if res.get("ok") and res["result"]["resting"] > 0:
                        open_oids.append(res["result"]["oid"])
            tests._conservation(c)
            exchange.sim_market(net, 15)
            tests._conservation(c)
        except Exception as e:
            out(f"FAIL proto seed={seed}: {type(e).__name__}: {e}")
            return False
        if (i + 1) % 250 == 0:
            rate = (i + 1) / (time.perf_counter() - t0)
            out(f"PROGRESS proto {i + 1}/{n_seeds} ok "
                f"({rate:.1f} seeds/s)")
    out(f"CLEAN proto {n_seeds} seeds in "
        f"{time.perf_counter() - t0:.0f}s")
    return True


# ------------------------------------------------------------------- evm
def soak_evm(n_seeds: int) -> bool:
    import test_evm as T

    RS = 100
    MIN_REDEEM = 5_00_000 * RS
    MIN_FEE = 1_000 * RS
    RESERVE = 1_00_00_000 * RS

    try:
        T.ART = T.compile_suite()
        T.W3 = T.start_anvil()
    except Exception as e:
        out(f"ERROR evm setup: {type(e).__name__}: {e}")
        return False
    out(f"evm ready: contracts compiled, anvil on :{T.ANVIL_PORT}")

    t0 = time.perf_counter()
    for i in range(n_seeds):
        seed = 200_000 + i
        rng = random.Random(seed)
        try:
            e = T.Env(T.ART)
            e.attest(RESERVE)
            m = {"supply": 0, "bal": {e.ap: 0, e.user: 0},
                 "bl": set(), "paused": False}

            def mined(fn, sender):
                # wait for the receipt and require status==1, so a tx that
                # silently fails to mine can never masquerade as success
                # (the node-reuse race that produced the false positive)
                h = fn.transact({"from": sender})
                r = T.W3.eth.wait_for_transaction_receipt(h, timeout=30)
                if r["status"] != 1:
                    raise RuntimeError("tx mined with status 0")

            def try_tx(fn, sender, should_work):
                try:
                    mined(fn, sender)
                    if not should_work:
                        raise AssertionError("contract allowed forbidden op")
                except AssertionError:
                    raise
                except Exception:
                    if should_work:
                        raise AssertionError("contract refused allowed op")

            for step in range(80):
                op = rng.choice(["issue", "issue", "redeem", "transfer",
                                 "transfer", "blacklist", "pause"])
                if op == "issue":
                    amt = rng.randint(1, 30_00_000) * RS
                    ok = (e.ap not in m["bl"] and not m["paused"]
                          and RESERVE >= m["supply"] + amt)
                    try_tx(e.sinr.functions.issue(amt), e.ap, ok)
                    if ok:
                        m["supply"] += amt
                        m["bal"][e.ap] += amt
                elif op == "redeem":
                    amt = rng.randint(1_00_000, 15_00_000) * RS
                    ok = (e.ap not in m["bl"] and amt >= MIN_REDEEM
                          and m["bal"][e.ap] >= amt)
                    try_tx(e.sinr.functions.redeem(amt), e.ap, ok)
                    if ok:
                        m["supply"] -= amt
                        m["bal"][e.ap] -= amt
                elif op == "transfer":
                    frm, to = rng.choice([(e.ap, e.user), (e.user, e.ap)])
                    amt = rng.randint(1, 5_00_000) * RS
                    ok = (not m["paused"] and frm not in m["bl"]
                          and to not in m["bl"] and m["bal"][frm] >= amt)
                    try_tx(e.sinr.functions.transfer(to, amt), frm, ok)
                    if ok:
                        m["bal"][frm] -= amt
                        m["bal"][to] += amt
                elif op == "blacklist":
                    who = rng.choice([e.ap, e.user])
                    on = who not in m["bl"]
                    mined(e.sinr.functions.setBlacklist(who, on), e.owner)
                    (m["bl"].add if on else m["bl"].discard)(who)
                else:
                    m["paused"] = not m["paused"]
                    mined(e.sinr.functions.setPaused(m["paused"]), e.owner)

                got_supply = e.sinr.functions.totalSupply().call()
                if got_supply != m["supply"]:
                    raise AssertionError(
                        f"supply diverged step {step}: "
                        f"chain {got_supply} vs model {m['supply']}")
                for acct in (e.ap, e.user):
                    got = e.sinr.functions.balanceOf(acct).call()
                    if got != m["bal"][acct]:
                        raise AssertionError(
                            f"balance diverged step {step}")
        except Exception as ex:
            out(f"FAIL evm seed={seed}: {type(ex).__name__}: {ex}")
            return False
        if (i + 1) % 100 == 0:
            rate = (i + 1) / (time.perf_counter() - t0)
            out(f"PROGRESS evm {i + 1}/{n_seeds} ok "
                f"({rate:.2f} seeds/s)")
    out(f"CLEAN evm {n_seeds} seeds in "
        f"{time.perf_counter() - t0:.0f}s")
    return True


def main() -> int:
    proto_n = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    evm_n = int(sys.argv[2]) if len(sys.argv) > 2 else 2_000
    out(f"SOAK-START proto={proto_n} evm={evm_n} at "
        f"{time.strftime('%Y-%m-%d %H:%M:%S')}")
    if not soak_proto(proto_n):
        out("SOAK-DONE result=FAIL stage=proto")
        return 1
    if not soak_evm(evm_n):
        out("SOAK-DONE result=FAIL stage=evm")
        return 1
    out("SOAK-DONE result=CLEAN both fuzzers held on every seed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
