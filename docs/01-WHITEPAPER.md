# SAATHI — The Society Economy Coin
### Whitepaper v1.0 — July 2026
**Status: DRAFT for review · [ENTITY NAME PLACEHOLDER] · saathi.example [REPLACE]**

---

## Abstract

SAATHI is the settlement and governance token of the Saathi network: a
payments and asset layer for residential communities, built around four
proven primitives — a low-fee high-throughput chain, an INR-referenced
stablecoin (SINR), tokenized real-world community assets, and
decentralized oracle infrastructure — combined with the layers those
primitives are missing: guaranteed exit liquidity for tokenized assets,
protocol-level fraud detection, and compliance-aware transfers.

The network serves a concrete, existing user base: housing societies
using the Society Saathi application suite for maintenance collection,
vendor payments, staff management, and community fundraising.

## 1. Problem

Residential societies move large sums (maintenance, vendor contracts,
capital projects) through opaque, manual rails. Community capital
projects — solar roofs, EV charging, equipment — are funded by lump-sum
levies because there is no instrument for fractional resident investment
with a credible exit. Existing crypto rails solve minting and moving
value but not: (a) exiting a tokenized asset on demand, (b) fraud
protection appropriate for retail residents, (c) compliance at the
transfer level.

## 2. Architecture

**Settlement chain.** Proof-of-stake, ed25519 signatures, sub-second
slots; benchmarked at 4,000–6,600 TPS in prototype. The public token
contracts are deployed on established EVM networks (Polygon, BSC; see
§7) rather than requiring exchanges to integrate a custom chain.

**SINR stablecoin.** INR-referenced, fully reserved. Issuance is
restricted to registered Authorized Participants and is double-gated: an
internal fiat ledger AND an on-chain attestation quorum must both cover
the new supply at mint time. Redemptions burn 1:1 (minimum ₹5,00,000;
fee 0.1%, minimum ₹1,000 — mirroring established stablecoin market
practice). Redemptions are never gated by pause states: exits do not
close.

**Reserve attestation.** A quorum of independent attesters posts the
audited bank reserve on-chain; consumers read the *minimum* of fresh
reports (the most conservative honest view). Stale attestations (>24h)
automatically halt new issuance until re-attested. A single rogue
attester can therefore block minting but can never enable over-minting.

**RWA module.** Societies tokenize revenue-generating assets (e.g. solar
generation) into fractional units priced by oracle NAV, with KYC
allowlists enforced at every transfer.

**NAV ATM (exit liquidity).** A standing redemption pool buys RWA units
back at oracle NAV minus a dynamic fee (0.10% when full, surging to
2.00% as the pool drains), with issuer settlement restoring the pool.
Holders get 24/7 exits; panic pricing is handled by the surge curve
rather than by freezing withdrawals.

**Burn-ratio pulse.** The protocol monitors trailing mint/burn volume.
In net-redemption regimes ("contraction") defenses harden automatically:
the ATM fee floor doubles and new issuance requires a 102% reserve
buffer. Supply expands and contracts with demand — as with USDT — but
the system reacts to outflows instead of ignoring them.

**Fraud engine.** Protocol-level transaction screening: velocity,
structuring (sub-threshold splitting), circular-flow detection,
counterparty taint, wash-trade prevention on the order book, and
risk-scored auto-freeze with human ops review. Thresholds are calibrated
statistically from observed traffic rather than hardcoded.

## 3. The SAATHI token

Fixed supply: **100,000,000 SAATHI**. No further minting is possible
(enforced in the contract constructor).

Utility:
1. **Security** — validator staking on the settlement chain.
2. **Insurance backstop** — staked SAATHI is first-loss capital behind
   the NAV ATM and receives 20% of ATM fees; the guarantee fund is what
   lets the ATM quote tight exit fees credibly.
3. **Bonding** — attesters, arbitrators and fraud-ops roles post SAATHI
   and are slashed for provable misbehavior.
4. **Governance** — asset listings, compliance-regime onboarding,
   parameter changes.

## 4. Token distribution

| Allocation | % | Amount | Vesting |
|---|---|---|---|
| Public sale | 30% | 30,000,000 | Per-round cliffs + linear vesting |
| Team | 20% | 20,000,000 | [12-month cliff, 36-month linear — CONFIRM] |
| Ecosystem & rewards | 20% | 20,000,000 | Released against usage milestones |
| Insurance fund | 15% | 15,000,000 | Locked; slashable backstop |
| Treasury | 15% | 15,000,000 | Multisig, published policy |

Sale proceeds fund development of the Society Saathi application suite.
All vesting is enforced by on-chain escrow (see Tokenomics document §3).

## 5. Compliance posture

- SINR primary market restricted to KYC'd Authorized Participants.
- RWA transfers restricted to allowlisted/KYC'd wallets at contract level.
- Blacklist + destroy-black-funds capability mirroring USDT practice,
  governed by the published AML policy (doc 07).
- India: token activity is structured for FIU-IND-registered venues; VDA
  tax (30%) and TDS (1%) obligations acknowledged. SINR public issuance
  deferred until an appropriate regulated structure exists (doc 06).

## 6. Security

The contract suite was developed with a test-first adversarial process:
66 automated tests across prototype and contracts, including a
differential fuzzer; six security findings identified internally and
fixed pre-deployment with permanent regression tests (see the Internal
Security Assessment, doc 03). An independent third-party audit is a
listing prerequisite and is [SCHEDULED/COMPLETED — UPDATE with firm and
report link].

## 7. Deployments

| Network | Contract | Address |
|---|---|---|
| Polygon PoS | SaathiToken | [TO BE DEPLOYED] |
| Polygon PoS | SINRStable | [TO BE DEPLOYED] |
| Polygon PoS | ReserveAttestor | [TO BE DEPLOYED] |
| BSC | SaathiToken | [TO BE DEPLOYED] |

Ownership of all contracts: [SAFE MULTISIG ADDRESS], 2-of-3.

## 8. Roadmap

- **Phase 1 (done):** prototype chain, stablecoin, RWA + ATM, fraud
  engine, crowdsale; EVM contract suite tested.
- **Phase 2:** testnet + mainnet deployment, DEX liquidity, tracker
  listings, third-party audit.
- **Phase 3:** CEX listings (India-first), SAATHI staking, first society
  RWA pilots.
- **Phase 4:** SINR regulated issuance, cross-chain (CCIP), credit
  scoring layer.

## 9. Risk factors (summary — full list in doc 06)

Smart-contract risk despite testing and audit; regulatory change in
Indian VDA/stablecoin treatment; reserve/banking counterparty risk for
SINR; liquidity risk in early markets; key-management risk mitigated but
not eliminated by multisig; oracle/attester collusion risk mitigated by
quorum-minimum design.

## 10. Disclaimers

This document describes intended functionality and is not an offer of
securities, a solicitation of investment, or financial advice. Token
purchases involve total-loss risk. Nothing here constitutes a promise of
profit or of listing on any venue. [LEGAL COUNSEL TO REVIEW AND EXPAND.]
