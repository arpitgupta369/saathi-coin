"""SAATHI Chain — core ledger.

A single-process proof-of-stake chain prototype in the style of the Vajra
prototype on this machine: ed25519-signed transactions, round-robin block
proposers weighted by stake, deterministic state machine, sub-second slots.

Everything that changes state goes through Chain.submit() -> mempool ->
produce_block() -> apply(). Modules (tokens, oracle, fraud, crowdsale, atm)
register handlers for their transaction types.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field

from nacl.signing import SigningKey, VerifyKey
from nacl.exceptions import BadSignatureError

CHAIN_ID = "saathi-1"
SLOT_MS = 400          # 0.4s block slots
BASE_FEE = 10          # flat gas fee in smallest SINR unit (paise) or SAATHI
DECIMALS = 100         # all balances are integer paise / centi-units


def h256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


class Wallet:
    """Keypair + convenience signer."""

    def __init__(self, seed: bytes | None = None):
        self._sk = SigningKey(seed) if seed else SigningKey.generate()
        self.address = "sx" + self._sk.verify_key.encode().hex()[:40]
        self.pubkey = self._sk.verify_key.encode().hex()
        self.nonce = 0

    def sign_tx(self, tx_type: str, payload: dict, nonce: int | None = None) -> dict:
        tx = {
            "chain_id": CHAIN_ID,
            "type": tx_type,
            "from": self.address,
            "pubkey": self.pubkey,
            "nonce": self.nonce if nonce is None else nonce,
            "payload": payload,
            "ts": time.time(),
        }
        digest = h256(canonical(tx))
        sig = self._sk.sign(bytes.fromhex(digest)).signature.hex()
        tx["hash"] = digest
        tx["sig"] = sig
        if nonce is None:
            self.nonce += 1
        return tx


def verify_tx_signature(tx: dict) -> bool:
    try:
        body = {k: v for k, v in tx.items() if k not in ("hash", "sig")}
        digest = h256(canonical(body))
        if digest != tx.get("hash"):
            return False
        vk = VerifyKey(bytes.fromhex(tx["pubkey"]))
        vk.verify(bytes.fromhex(digest), bytes.fromhex(tx["sig"]))
        expected_addr = "sx" + tx["pubkey"][:40]
        return expected_addr == tx["from"]
    except (BadSignatureError, KeyError, ValueError):
        return False


@dataclass
class Block:
    height: int
    prev_hash: str
    proposer: str
    txs: list = field(default_factory=list)
    ts: float = field(default_factory=time.time)
    hash: str = ""

    def seal(self) -> "Block":
        body = {
            "height": self.height,
            "prev_hash": self.prev_hash,
            "proposer": self.proposer,
            "tx_hashes": [t["hash"] for t in self.txs],
            "ts": self.ts,
        }
        self.hash = h256(canonical(body))
        return self


class Chain:
    def __init__(self):
        self.blocks: list[Block] = []
        self.mempool: list[dict] = []
        self.seen_hashes: set[str] = set()
        self.nonces: dict[str, int] = {}          # account -> next expected nonce
        self.validators: dict[str, int] = {}      # address -> stake (SAATHI centi)
        self.handlers: dict[str, callable] = {}   # tx type -> fn(chain, tx) -> result
        self.receipts: dict[str, dict] = {}       # tx hash -> {ok, info}
        self.state: dict = {}                     # shared module state bag
        self.hooks_pre_apply: list = []           # fns(chain, tx) -> None | str(reject reason)
        genesis = Block(0, "0" * 64, "genesis").seal()
        self.blocks.append(genesis)

    # -- module wiring -------------------------------------------------
    def register(self, tx_type: str, handler) -> None:
        self.handlers[tx_type] = handler

    def add_pre_apply_hook(self, fn) -> None:
        self.hooks_pre_apply.append(fn)

    # -- validators ----------------------------------------------------
    def add_validator(self, address: str, stake: int) -> None:
        if stake <= 0:
            raise ValueError("stake must be positive")
        self.validators[address] = self.validators.get(address, 0) + stake

    def pick_proposer(self, height: int) -> str:
        if not self.validators:
            return "solo"
        # stake-weighted deterministic rotation
        entries = sorted(self.validators.items())
        total = sum(s for _, s in entries)
        seed = int(h256(f"{self.blocks[-1].hash}:{height}".encode()), 16) % total
        acc = 0
        for addr, stake in entries:
            acc += stake
            if seed < acc:
                return addr
        return entries[-1][0]

    # -- tx lifecycle ----------------------------------------------------
    def submit(self, tx: dict) -> dict:
        if tx.get("chain_id") != CHAIN_ID:
            return {"ok": False, "err": "wrong chain id"}
        if tx.get("hash") in self.seen_hashes:
            return {"ok": False, "err": "replay: tx already seen"}
        if not verify_tx_signature(tx):
            return {"ok": False, "err": "bad signature"}
        if tx["type"] not in self.handlers:
            return {"ok": False, "err": f"unknown tx type {tx['type']}"}
        expected = self.nonces.get(tx["from"], 0)
        pending_same = sum(1 for t in self.mempool if t["from"] == tx["from"])
        if tx["nonce"] != expected + pending_same:
            return {"ok": False, "err": f"bad nonce {tx['nonce']} (expected {expected + pending_same})"}
        self.mempool.append(tx)
        self.seen_hashes.add(tx["hash"])
        return {"ok": True, "hash": tx["hash"]}

    def produce_block(self, max_txs: int = 500) -> Block:
        height = len(self.blocks)
        proposer = self.pick_proposer(height)
        batch, self.mempool = self.mempool[:max_txs], self.mempool[max_txs:]
        block = Block(height, self.blocks[-1].hash, proposer, batch).seal()
        for tx in batch:
            self._apply(tx)
        self.blocks.append(block)
        return block

    def _apply(self, tx: dict) -> None:
        for hook in self.hooks_pre_apply:
            reason = hook(self, tx)
            if reason:
                self.receipts[tx["hash"]] = {"ok": False, "err": f"blocked: {reason}"}
                self.nonces[tx["from"]] = self.nonces.get(tx["from"], 0) + 1
                return
        try:
            result = self.handlers[tx["type"]](self, tx)
            self.receipts[tx["hash"]] = {"ok": True, "result": result}
        except Exception as e:  # handler rejected: state must be untouched by convention
            self.receipts[tx["hash"]] = {"ok": False, "err": str(e)}
        self.nonces[tx["from"]] = self.nonces.get(tx["from"], 0) + 1

    # -- convenience: submit + mine in one step (demo/tests) ------------
    def exec(self, tx: dict) -> dict:
        sub = self.submit(tx)
        if not sub["ok"]:
            return sub
        self.produce_block()
        return self.receipts[tx["hash"]]

    def receipt(self, tx_hash: str) -> dict:
        return self.receipts.get(tx_hash, {"ok": False, "err": "unknown tx"})

    @property
    def height(self) -> int:
        return len(self.blocks) - 1
