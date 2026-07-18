# SINR Proof-of-Reserve & Transparency Policy
### v1.0 — July 2026

## 1. Backing standard

Every SINR in circulation is backed 1:1 by INR held in the designated
omnibus account(s) at [BANK NAME(S) — FILL]. Reserves are held only in:
cash and overnight/liquid instruments [DEFINE eligible assets with
counsel]. No SINR is minted against receivables, loans, or affiliated
paper.

## 2. On-chain enforcement (what the contract guarantees)

- Minting is possible **only** when the on-chain attested reserve covers
  the entire post-mint supply (`attestedReserve() >= totalSupply + mint`).
- The attested value is the **minimum** of fresh reports from a quorum
  (≥2) of independent attesters — the most conservative honest view.
- Reports expire after 24 hours; stale attestation halts all new
  issuance automatically until re-attested. Redemption is never halted.
- During net-redemption regimes (burn ratio > 1.15 over the trailing
  window), new issuance requires a 102% buffer.

## 3. Attesters

| Role | Party | Independence requirement |
|---|---|---|
| Attester 1 | [ACCOUNTING FIRM — FILL] | No equity or token allocation |
| Attester 2 | [TRUSTEE/BANK API — FILL] | Direct bank-data source |
| Attester 3 (optional) | [FILL] | Distinct infrastructure |

Attesters post daily (minimum) and after every primary-market operation.
Attester keys: hardware-backed, no shared custody with the issuer.

## 4. Publication

- **Real-time:** public transparency endpoint/page showing supply,
  attested reserve, backing ratio, per-AP issued/redeemed totals, and
  the full mint/burn log (all values also reconstructable from chain
  events `Issued`/`Redeemed`/`Attested`).
- **Monthly:** attestation letter from [ACCOUNTING FIRM] reconciling
  bank statements to on-chain supply, published at [URL].
- **Incident disclosure:** any backing shortfall, attester failure, or
  bank incident disclosed within 24h at [URL/handle].

## 5. Primary market rules

- Counterparties: registered Authorized Participants only (executed AP
  agreement, KYC/KYB, sanctions screening).
- Issuance: AP wires INR → funds credited to omnibus ledger → attesters
  refresh → AP calls `issue()`; tokens mint to the AP wallet only.
- Redemption: minimum ₹5,00,000; fee 0.1% (minimum ₹1,000) deducted from
  the fiat wire; tokens burn in full; wire T+1 or better.
- Blacklisted wallets cannot issue, redeem, send, or receive; frozen
  balances may be destroyed pursuant to the AML policy (doc 07) and
  lawful orders.

## 6. Segregation & bankruptcy remoteness

Reserve accounts are segregated from operating funds; [STRUCTURE —
trust/escrow arrangement TO BE ESTABLISHED WITH COUNSEL] is intended to
keep reserves out of the issuer's insolvency estate. [This section is a
commitment of intent until the legal structure is executed — flag to
exchanges accordingly.]
