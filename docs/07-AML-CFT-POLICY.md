# AML / CFT & Sanctions Policy — Saathi Network
### v1.0 — July 2026 · [ENTITY NAME] · to be adopted by the board

> Draft policy for counsel/compliance review before adoption. Exchanges
> request this for issuers, especially of stablecoins.

## 1. Purpose & scope

Establishes anti-money-laundering, counter-terrorist-financing, and
sanctions controls for the Saathi network: the SINR stablecoin primary
market, RWA tokenization, the NAV ATM, and treasury operations. Aligned
to FATF recommendations and India PMLA/FIU-IND obligations. [Counsel to
map to each operating jurisdiction.]

## 2. Governance

- **Compliance Officer / Principal Officer (FIU-IND):** [NAME, ROLE — to
  be appointed]; authority to freeze, blacklist, and file reports.
- Board-level review of this policy at least annually.
- Independent testing of controls [annual, by whom — FILL].

## 3. Customer due diligence

- **Authorized Participants (SINR):** full KYB — incorporation docs,
  UBO identification, director KYC, source-of-funds, sanctions
  screening, executed AP agreement. Re-verified annually and on trigger.
- **RWA investors / residents:** KYC tiers enforced on-chain via the
  allowlist and passport level; RWA creation requires elevated tier.
- **Sanctions screening:** all counterparties screened against UN,
  OFAC, EU, MHA (India) lists at onboarding and continuously; no
  dealing with listed persons or comprehensively sanctioned
  jurisdictions.

## 4. On-chain controls (enforced in contract/protocol)

- **Blacklist:** owner (multisig) can blacklist an address; blacklisted
  wallets cannot send, receive, issue, or redeem.
- **Destroy-black-funds:** frozen balances may be burned pursuant to
  this policy and lawful order, with recorded justification.
- **Pause:** emergency transfer halt (redemptions remain open except for
  blacklisted parties).
- **Fraud engine:** velocity, structuring, circular-flow, taint, and
  wash-trade detection; risk-scored auto-freeze pending human review;
  all alerts logged and retained.

## 5. Transaction monitoring & reporting

- Thresholds calibrated from observed traffic (not static) and reviewed
  [quarterly].
- Suspicious activity → internal escalation → STR/SAR to FIU-IND (and
  other relevant FIUs) within statutory timelines.
- Cash/large-transaction and cross-border reporting per local law.
- **Travel Rule:** originator/beneficiary information exchanged with
  counterpart VASPs for qualifying transfers [implementation approach —
  FILL].

## 6. Record keeping

KYC records, transaction records, and alert dispositions retained for
[statutory period — India PMLA: 5 years from transaction/relationship
end — CONFIRM], available to regulators on lawful request.

## 7. Freeze / seizure handling

Documented workflow for lawful-authority freeze and seizure orders:
verification of order authenticity, execution via blacklist/destroy,
counsel sign-off, and record retention.

## 8. Training

All personnel and role-holders (attesters, ops) receive AML/CFT training
at onboarding and annually.

## 9. Review

This policy is a draft framework; sections marked [FILL]/[CONFIRM]
require completion by the appointed Compliance Officer and counsel prior
to board adoption and prior to any exchange submission.
