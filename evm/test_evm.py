"""EVM contract tests for the SAATHI suite.

Compiles SaathiSuite.sol with solc (via py-solc-x) and runs it against a
local Anvil node (Foundry) — a real EVM, no real blockchain, no gas money.
py-evm was not an option here: its safe-pysha3 dependency needs MSVC to
build on Python 3.13, while Anvil ships as a standalone binary.

Run: python test_evm.py
"""

from __future__ import annotations

import atexit
import subprocess
import time
import traceback
from pathlib import Path

import solcx
from web3 import Web3

HERE = Path(__file__).parent
ANVIL = Path(r"C:\Users\PC-PC\Desktop\.github\tools\foundry\anvil.exe")
ANVIL_PORT = 8599
SOLC_VERSION = "0.8.24"
RESULTS = []
W3 = None


def start_anvil() -> Web3:
    proc = subprocess.Popen(
        [str(ANVIL), "--port", str(ANVIL_PORT), "--silent"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    atexit.register(proc.kill)
    w3 = Web3(Web3.HTTPProvider(f"http://127.0.0.1:{ANVIL_PORT}"))
    for _ in range(100):
        try:
            if w3.is_connected() and w3.eth.accounts:
                return w3
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError("anvil did not come up")


def test(name):
    def deco(fn):
        RESULTS.append((name, fn))
        return fn
    return deco


def compile_suite():
    if SOLC_VERSION not in [str(v) for v in solcx.get_installed_solc_versions()]:
        print(f"downloading solc {SOLC_VERSION}...")
        solcx.install_solc(SOLC_VERSION)
    out = solcx.compile_files(
        [HERE / "SaathiSuite.sol"],
        output_values=["abi", "bin"],
        solc_version=SOLC_VERSION,
        optimize=True,
        optimize_runs=200,
    )
    return {key.split(":")[-1]: val for key, val in out.items()}


class Env:
    """Fresh contract instances on the shared Anvil node."""

    def __init__(self, artifacts):
        self.w3 = W3
        accts = self.w3.eth.accounts
        (self.owner, self.treasury, self.ap, self.user,
         self.att1, self.att2, self.evil) = accts[:7]
        self.w3.eth.default_account = self.owner

        self.saathi = self._deploy(artifacts, "SaathiToken", self.treasury)
        self.attestor = self._deploy(artifacts, "ReserveAttestor", 2)
        self.sinr = self._deploy(artifacts, "SINRStable", self.attestor.address)

        for a in (self.att1, self.att2):
            self.attestor.functions.setAttester(a, True).transact()
        self.sinr.functions.setAP(self.ap, True).transact()

    def time_travel(self, seconds: int):
        self.w3.provider.make_request("evm_increaseTime", [seconds])
        self.w3.provider.make_request("evm_mine", [])

    def _deploy(self, artifacts, name, *args):
        art = artifacts[name]
        contract = self.w3.eth.contract(abi=art["abi"], bytecode=art["bin"])
        tx = contract.constructor(*args).transact()
        receipt = self.w3.eth.wait_for_transaction_receipt(tx)
        return self.w3.eth.contract(address=receipt.contractAddress,
                                    abi=art["abi"])

    def attest(self, value, who=None):
        for a in ([who] if who else (self.att1, self.att2)):
            self.attestor.functions.attest(value).transact({"from": a})

    def expect_revert(self, fn, needle, sender=None):
        try:
            fn.transact({"from": sender} if sender else {})
        except Exception as e:
            assert needle in str(e), f"wanted '{needle}' in: {e}"
            return
        raise AssertionError(f"expected revert containing '{needle}'")


ART = None
RS = 100  # paise per rupee


@test("SAATHI: fixed 100M supply to treasury; transfer and burn work")
def t_saathi():
    e = Env(ART)
    assert e.saathi.functions.totalSupply().call() == 100_000_000 * 10**18
    assert e.saathi.functions.balanceOf(e.treasury).call() == 100_000_000 * 10**18
    e.saathi.functions.transfer(e.user, 5_000 * 10**18).transact({"from": e.treasury})
    assert e.saathi.functions.balanceOf(e.user).call() == 5_000 * 10**18
    e.saathi.functions.burn(1_000 * 10**18).transact({"from": e.user})
    assert e.saathi.functions.totalSupply().call() == 99_999_000 * 10**18


@test("attestor: quorum required, minimum of fresh reports wins")
def t_attestor():
    e = Env(ART)
    e.expect_revert(e.sinr.functions.issue(1), "attestation quorum not met",
                    sender=e.ap)
    e.attest(9_00_00_000 * RS, who=e.att1)   # only 1 of quorum 2
    e.expect_revert(e.sinr.functions.issue(1), "attestation quorum not met",
                    sender=e.ap)
    e.attest(5_00_00_000 * RS, who=e.att2)   # quorum met; min = 5 crore
    assert e.attestor.functions.attestedReserve().call() == 5_00_00_000 * RS


@test("SINR: AP issues 1:1 up to attested reserve, over-issue reverts")
def t_issue():
    e = Env(ART)
    e.attest(10_00_000 * RS)                 # Rs 10 lakh attested
    e.expect_revert(e.sinr.functions.issue(1), "not an authorized participant",
                    sender=e.user)
    e.sinr.functions.issue(6_00_000 * RS).transact({"from": e.ap})
    assert e.sinr.functions.totalSupply().call() == 6_00_000 * RS
    e.expect_revert(e.sinr.functions.issue(5_00_000 * RS),
                    "attested reserve below new supply", sender=e.ap)


@test("SINR: redeem enforces minimum and USDT-style fee (0.1%, min Rs 1k)")
def t_redeem():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(30_00_000 * RS).transact({"from": e.ap})
    e.expect_revert(e.sinr.functions.redeem(10_000), "below minimum redemption",
                    sender=e.ap)
    tx = e.sinr.functions.redeem(20_00_000 * RS).transact({"from": e.ap})
    rec = e.w3.eth.wait_for_transaction_receipt(tx)
    ev = e.sinr.events.Redeemed().process_receipt(rec)[0]["args"]
    assert ev["burned"] == 20_00_000 * RS
    assert ev["fee"] == 20_00_000 * RS * 10 // 10_000  # 0.1% = Rs 2,000 > min
    assert ev["wiredOut"] == ev["burned"] - ev["fee"]
    assert e.sinr.functions.totalSupply().call() == 10_00_000 * RS
    # small redemption pays the Rs 1,000 minimum fee instead
    tx = e.sinr.functions.redeem(5_00_000 * RS).transact({"from": e.ap})
    rec = e.w3.eth.wait_for_transaction_receipt(tx)
    ev = e.sinr.events.Redeemed().process_receipt(rec)[0]["args"]
    assert ev["fee"] == 1_000 * RS


@test("blacklist blocks both directions; destroyBlackFunds wipes balance")
def t_blacklist():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.transfer(e.evil, 2_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setBlacklist(e.evil, True).transact()
    e.expect_revert(e.sinr.functions.transfer(e.user, 1), "sender blacklisted",
                    sender=e.evil)
    e.expect_revert(e.sinr.functions.transfer(e.evil, 1),
                    "recipient blacklisted", sender=e.ap)
    supply0 = e.sinr.functions.totalSupply().call()
    e.sinr.functions.destroyBlackFunds(e.evil).transact()
    assert e.sinr.functions.balanceOf(e.evil).call() == 0
    assert e.sinr.functions.totalSupply().call() == supply0 - 2_00_000 * RS


@test("pause halts transfers; only owner controls admin functions")
def t_admin():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setPaused(True).transact()
    e.expect_revert(e.sinr.functions.transfer(e.user, 1), "transfers paused",
                    sender=e.ap)
    e.sinr.functions.setPaused(False).transact()
    e.sinr.functions.transfer(e.user, 1).transact({"from": e.ap})
    for fn in (e.sinr.functions.setAP(e.evil, True),
               e.sinr.functions.setBlacklist(e.user, True),
               e.sinr.functions.setPaused(True),
               e.attestor.functions.setAttester(e.evil, True)):
        e.expect_revert(fn, "not owner", sender=e.evil)


@test("blacklisted spender cannot move third-party funds via transferFrom")
def t_blacklisted_spender():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    # ap grants evil an allowance BEFORE evil gets blacklisted
    e.sinr.functions.approve(e.evil, 5_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setBlacklist(e.evil, True).transact()
    # evil now tries to move ap's clean funds to a clean address
    e.expect_revert(
        e.sinr.functions.transferFrom(e.ap, e.user, 1_00_000 * RS),
        "blacklisted", sender=e.evil)


@test("regression: re-added attester cannot fake quorum via duplicates")
def t_dup_attester():
    e = Env(ART)
    # remove att2, re-add att1 twice around a removal; only att1 reports
    e.attestor.functions.setAttester(e.att2, False).transact()
    e.attestor.functions.setAttester(e.att1, False).transact()
    e.attestor.functions.setAttester(e.att1, True).transact()
    e.attest(5_00_00_000 * RS, who=e.att1)
    # one real attester must NOT satisfy quorum=2, duplicates or not
    e.expect_revert(e.sinr.functions.issue(1), "attestation quorum not met",
                    sender=e.ap)


@test("blacklisted AP can neither issue nor redeem")
def t_blacklisted_ap():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setBlacklist(e.ap, True).transact()
    e.expect_revert(e.sinr.functions.issue(1_00_000 * RS),
                    "blacklisted", sender=e.ap)
    e.expect_revert(e.sinr.functions.redeem(5_00_000 * RS),
                    "blacklisted", sender=e.ap)


@test("pause halts issuance; redemptions stay open (exits never close)")
def t_paused_issue():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setPaused(True).transact()
    e.expect_revert(e.sinr.functions.issue(1_00_000 * RS),
                    "paused", sender=e.ap)
    # redemption is the exit door — it must work even during a pause
    e.sinr.functions.redeem(5_00_000 * RS).transact({"from": e.ap})


@test("ownership transfer is two-step: pending owner must accept")
def t_two_step_owner():
    e = Env(ART)
    e.sinr.functions.transferOwnership(e.user).transact()
    # until acceptance, the old owner still holds control
    assert e.sinr.functions.owner().call() == e.owner
    e.sinr.functions.setPaused(True).transact()  # old owner still works
    e.expect_revert(e.sinr.functions.acceptOwnership(), "not pending owner",
                    sender=e.evil)
    e.sinr.functions.acceptOwnership().transact({"from": e.user})
    assert e.sinr.functions.owner().call() == e.user
    e.expect_revert(e.sinr.functions.setPaused(False), "not owner",
                    sender=e.owner)
    e.sinr.functions.setPaused(False).transact({"from": e.user})


@test("stale attestations stop new issuance until re-attested")
def t_stale():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(1_00_000 * RS).transact({"from": e.ap})
    e.time_travel(2 * 86400)  # 2 days later
    e.expect_revert(e.sinr.functions.issue(1_00_000 * RS),
                    "attestation quorum not met", sender=e.ap)
    e.attest(50_00_000 * RS)  # fresh attestation restores issuance
    e.sinr.functions.issue(1_00_000 * RS).transact({"from": e.ap})


@test("DD claim: SAATHI has no mint, pause, blacklist, or useful owner power")
def t_saathi_ownerless():
    e = Env(ART)
    # the listed asset must expose no admin surface beyond ERC-20 + burn
    abi_fns = {f["name"] for f in e.saathi.abi if f.get("type") == "function"}
    for forbidden in ("mint", "pause", "setPaused", "setBlacklist",
                      "setAP", "destroyBlackFunds",
                      "owner", "transferOwnership", "acceptOwnership"):
        assert forbidden not in abi_fns, f"SAATHI exposes {forbidden}()"
    # owner cannot reduce anyone's balance or mint to itself by any path
    assert e.saathi.functions.balanceOf(e.treasury).call() == 100_000_000 * 10**18
    assert e.saathi.functions.totalSupply().call() == 100_000_000 * 10**18


@test("allowance: transferFrom decrements, blocks over-spend, keeps infinite")
def t_allowance():
    e = Env(ART)
    e.saathi.functions.transfer(e.user, 1_000 * 10**18).transact({"from": e.treasury})
    e.saathi.functions.approve(e.ap, 400 * 10**18).transact({"from": e.user})
    e.saathi.functions.transferFrom(e.user, e.evil, 250 * 10**18).transact({"from": e.ap})
    assert e.saathi.functions.allowance(e.user, e.ap).call() == 150 * 10**18
    e.expect_revert(e.saathi.functions.transferFrom(e.user, e.evil, 200 * 10**18),
                    "allowance too low", sender=e.ap)
    MAX = 2**256 - 1
    e.saathi.functions.approve(e.ap, MAX).transact({"from": e.user})
    e.saathi.functions.transferFrom(e.user, e.evil, 100 * 10**18).transact({"from": e.ap})
    assert e.saathi.functions.allowance(e.user, e.ap).call() == MAX  # not decremented


@test("removed AP can no longer issue or redeem")
def t_removed_ap():
    e = Env(ART)
    e.attest(50_00_000 * RS)
    e.sinr.functions.issue(10_00_000 * RS).transact({"from": e.ap})
    e.sinr.functions.setAP(e.ap, False).transact()
    e.expect_revert(e.sinr.functions.issue(1_00_000 * RS),
                    "not an authorized participant", sender=e.ap)
    e.expect_revert(e.sinr.functions.redeem(5_00_000 * RS),
                    "not an authorized participant", sender=e.ap)


@test("removing a compromised attester immediately drops it from quorum")
def t_removed_attester_quorum():
    e = Env(ART)
    # add a 3rd attester, all three post fresh reports, quorum is 2
    e.attestor.functions.setAttester(e.user, True).transact()
    e.attest(5_00_00_000 * RS)                       # att1 + att2
    e.attestor.functions.attest(5_00_00_000 * RS).transact({"from": e.user})
    assert e.attestor.functions.attestedReserve().call() == 5_00_00_000 * RS
    # compromise: remove att1 and att2; their fresh reports must not count
    e.attestor.functions.setAttester(e.att1, False).transact()
    e.attestor.functions.setAttester(e.att2, False).transact()
    e.expect_revert(e.sinr.functions.issue(1), "attestation quorum not met",
                    sender=e.ap)


@test("differential fuzz: 80 random ops match a mirror model exactly")
def t_fuzz_differential():
    import os
    import random as _r
    rng = _r.Random(int(os.environ.get("FUZZ_SEED", "2026")))
    e = Env(ART)
    RESERVE = 1_00_00_000 * RS  # Rs 1 crore attested, kept fresh
    e.attest(RESERVE)
    MIN_REDEEM = 5_00_000 * RS
    MIN_FEE = 1_000 * RS

    m = {"supply": 0, "bal": {e.ap: 0, e.user: 0}, "bl": set(), "paused": False}

    def try_tx(fn, sender, should_work):
        try:
            fn.transact({"from": sender})
            assert should_work, "contract allowed an op the model forbids"
        except AssertionError:
            raise
        except Exception:
            assert not should_work, "contract refused an op the model allows"

    for step in range(80):
        op = rng.choice(["issue", "issue", "redeem", "transfer", "transfer",
                         "blacklist", "pause"])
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
            ok = (not m["paused"] and frm not in m["bl"] and to not in m["bl"]
                  and m["bal"][frm] >= amt)
            try_tx(e.sinr.functions.transfer(to, amt), frm, ok)
            if ok:
                m["bal"][frm] -= amt
                m["bal"][to] += amt
        elif op == "blacklist":
            who = rng.choice([e.ap, e.user])
            on = who not in m["bl"]
            e.sinr.functions.setBlacklist(who, on).transact()
            (m["bl"].add if on else m["bl"].discard)(who)
        else:
            m["paused"] = not m["paused"]
            e.sinr.functions.setPaused(m["paused"]).transact()

        assert e.sinr.functions.totalSupply().call() == m["supply"], \
            f"supply diverged at step {step}"
        for acct in (e.ap, e.user):
            assert e.sinr.functions.balanceOf(acct).call() == m["bal"][acct], \
                f"balance of {acct} diverged at step {step}"


def main():
    global ART, W3
    print(f"compiling SaathiSuite.sol with solc {SOLC_VERSION}...")
    ART = compile_suite()
    print(f"compiled: {', '.join(ART)}")
    W3 = start_anvil()
    print(f"anvil up on :{ANVIL_PORT} with {len(W3.eth.accounts)} accounts\n")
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
    print(f"\n{passed}/{len(RESULTS)} passed in {time.perf_counter() - t0:.1f}s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
