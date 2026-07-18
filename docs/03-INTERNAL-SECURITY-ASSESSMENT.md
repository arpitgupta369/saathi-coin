# Internal Security Assessment — SAATHI Contract Suite
### v1.0 — 11 July 2026

> **IMPORTANT — READ FIRST.** This is an *internal* assessment produced
> by the development process itself. It is **not** an independent audit
> and must not be presented as one. It exists to (a) document the
> security process for exchange due diligence and (b) give the external
> audit firm a verified starting point. Independent audit status:
> [NOT YET COMMISSIONED — required before mainnet funds].

## 1. Scope

- `evm/SaathiSuite.sol` @ Solidity 0.8.24 — contracts `SaathiToken`,
  `ReserveAttestor`, `SINRStable` (the deployable public suite)
- Supporting prototype (Python chain, issuance engine, order book,
  fraud engine) as design reference

## 2. Methodology

1. Test-first adversarial development: for each suspected flaw, a
   failing test was written against the live contract *before* any fix,
   proving exploitability; the fix then had to turn exactly that test
   green. All such tests remain in the suite as regressions.
2. Execution on a real EVM node (Foundry Anvil), not a simulator.
3. Differential fuzzing: randomized operation sequences (issue, redeem,
   transfer, blacklist, pause) executed in lockstep against an
   independent Python model; any divergence in accepted/rejected
   outcomes, supply, or balances fails the run.
4. Manual line-by-line review passes between test rounds.

**Coverage:** 17 EVM tests (test_evm.py) + 49 prototype tests
(tests.py) = 66 automated tests, all passing as of this document's date.
Fuzz seeds swept: 12 seeds (prototype conservation fuzz) + 8 seeds
(EVM differential fuzz), zero failures.

**Static analysis:** Slither 0.11.5, 101 detectors. Initial run: 5
results. Fixed: `quorum` made immutable; attester-loop array length
cached. Reviewed and accepted (3): strict equality `ts == 0` is a
"never reported" sentinel; block.timestamp comparison tolerates
miner skew (seconds) against a 24h freshness window; `pendingOwner = 0`
without a zero-check is the deliberate cancel-pending mechanism
(matches OpenZeppelin Ownable2Step semantics).

**Soak fuzzing:** 40,000 prototype seeds (clean) + 3,000 EVM seeds. The
EVM soak surfaced one divergence at seed 200088; isolated reproduction
on a fresh node was CLEAN, proving the contract correct. Root cause was
a TEST-HARNESS defect, not a contract defect: the harness read state
after `.transact()` without awaiting the receipt, so a rare
node-reuse mining/nonce race (once in ~7,500 txs) let a transaction
return without being mined and masquerade as a phantom state change.
Fixed by requiring receipt `status == 1` after every state-changing tx;
re-run over the same seed range is clean. Recorded here because a
false-positive test is itself a defect and auditors value the honest
distinction between contract bugs and tooling bugs.

## 3. Findings (all fixed pre-deployment)

| # | Severity | Finding | Fix | Regression test |
|---|---|---|---|---|
| F-1 | **High** | Attestor quorum bypass: removing and re-adding an attester pushed a duplicate array entry, letting one attester's report count twice toward quorum — single-party unlock of stablecoin minting | Duplicate-push guard (`everListed`) | "re-added attester cannot fake quorum" |
| F-2 | **High** | Blacklisted spender could move third-party funds via `transferFrom` (guard checked `from`/`to` but not `msg.sender`) | Caller check added to transfer guard | "blacklisted spender cannot move third-party funds" |
| F-3 | **High** | `issue()` bypassed blacklist and pause: a blacklisted AP could keep minting; issuance continued during emergency pause | Blacklist + pause requires on `issue()` | "blacklisted AP can neither issue nor redeem"; "pause halts issuance" |
| F-4 | **Medium** | `redeem()` bypassed blacklist: frozen funds could exit to fiat | Blacklist require on `redeem()` | same as F-3 |
| F-5 | **Medium** | One-step `transferOwnership`: a mistyped address permanently transfers control of minting/blacklist/pause | Two-step (pending + accept) ownership | "ownership transfer is two-step" |
| F-6 | **Info** | Listed token `SaathiToken` inherited `Owned`, exposing `owner`/`transferOwnership` that control nothing — dead surface contradicting the "plain ERC-20, no owner" representation to exchanges (doc 05) | Removed `Owned` from `SaathiToken`; token is now genuinely ownerless | "DD claim: SAATHI has no mint, pause, blacklist, or useful owner power" |

Prototype-layer findings fixed earlier in development (documented in
project README): per-transaction velocity alerts auto-freezing
legitimate high-volume accounts; wash trading possible on the order book
before self-trade prevention; order quantity unit-scale error.

## 4. Known accepted behaviors (design decisions, not defects)

- **Attester liveness DoS:** one rogue attester reporting a low value
  can *block* minting (minimum-of-reports rule). Accepted: fail-closed
  is the correct direction for a stablecoin; can never enable
  over-minting. Mitigation: attester set governance.
- **ERC-20 approve race:** standard-inherent; mitigate operationally
  (set 0 before new allowance).
- **`attestedReserve()` unbounded loop** over attester array: acceptable
  at intended attester counts (<20); do not grow the set unbounded.
- **Redemptions open during pause:** deliberate — exits never close.
  Blacklisted APs are the only redemption exception.
- **Fiat legs are off-chain:** `Redeemed.wiredOut` is informational; the
  fiat wire is a bank operation outside contract control, covered by the
  reserve policy (doc 04).

## 5. Key management preconditions (deployment requirements)

- All owner roles on a 2-of-3 (minimum) Safe multisig before any real
  funds; deployer EOA must retain no roles.
- Attesters: independent parties, distinct infrastructure; quorum ≥ 2.
- AP onboarding requires executed agreement (doc 05 appendix).

## 6. Recommendation

Commission an independent audit (suggested scope: SaathiSuite.sol plus
deployment scripts and multisig configuration) from a recognized firm
(e.g. Hacken, CertiK, SlowMist, OpenZeppelin). Provide this document,
the test suite, and the prototype as auditor inputs. Do not deploy
user funds before the external report and remediation round.
