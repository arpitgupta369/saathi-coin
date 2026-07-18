# SAATHI Coin — Society Saathi chain (prototype)

One chain combining the four proven crypto pillars plus the layers they miss,
purpose-built for the Society Saathi app:

| Pillar | Implementation |
|---|---|
| Cheap fast chain | PoS, ed25519 signatures, 0.4s slots, ~4,000+ TPS (single process) |
| Stablecoin | SINR — INR-pegged (1 unit = 1 paisa), mint gated by proof-of-reserve |
| RWA tokenization | Fractional society assets (solar roof etc.), KYC allowlists, oracle NAV |
| Chainlink-style plumbing | Median oracle feeds, quorum, staleness rejection, proof-of-reserve |
| + Exit liquidity | NAV ATM: instant RWA exit at oracle NAV, surge fees, Monday settlement |
| + Fraud detection | velocity / structuring / circular-flow / taint / wash-trade rules, trainable thresholds, auto-freeze |
| + Fundraising | Crowdsale rounds: buyers pay SINR (funds the app), receive vested SAATHI |
| + USDT-style issuance | Authorized participants, fiat ledger, 1:1 mint/burn, Rs 5L min redemption, 0.1% fee (min Rs 1,000), transparency API |
| + Exchange | Escrowed limit-order book, maker-price matching, self-trade prevention, market sim where volume drives supply |
| + Burn-ratio pulse | Net redemptions ("contraction") auto-harden: ATM floor fee doubles, issuance needs 102% reserve buffer |

## Tokenomics (SAATHI, fixed 100M supply)
- 30% public sale (app fundraising) · 20% team · 20% ecosystem · 15% insurance fund · 15% treasury
- Utility: validator staking, first-loss insurance behind the ATM (earns 20% of ATM fees), governance

## Run
```
python api.py serve 8895     # console at http://127.0.0.1:8895
python tests.py              # 38-test suite
```
Console buttons: run the scripted demo story, benchmark, per-role quick actions
(resident pays maintenance / instant exit, investor buys units / funds the app,
scammer probes, ops unfreezes).

## Files
- `chain.py` — blocks, PoS proposer rotation, signed tx lifecycle, replay/nonce protection
- `tokens.py` — SAATHI / SINR / RWA handlers, KYC, NAV ATM
- `oracle.py` — operator quorum feeds, median aggregation, `get_value()` staleness guard
- `fraud.py` — pre-apply hook, scoring rules, ops blacklist/freeze
- `crowdsale.py` — sale rounds, vesting escrow, claims
- `issuance.py` — USDT-style AP issue/redeem engine, burn-ratio pulse, transparency
- `exchange.py` — order book, matching, cancels, wash-trade prevention, market sim
- `network.py` — genesis, named wallets, demo story, benchmark
- `api.py` + `console.html` — HTTP API + web console (server-held demo wallets)
- `evm/` — the public-chain version: `SaathiSuite.sol` (SAATHI ERC-20,
  ReserveAttestor, SINRStable — deploys unchanged on every EVM chain),
  `test_evm.py` (9 tests on a local Anvil node; Foundry binaries in
  `..\tools\foundry`), `DEPLOY.md` (per-chain guide incl. Solana SPL),
  `EXCHANGE-LISTING.md` (DEX/CEX registration process). Bugs found and
  fixed in review/testing (17-test suite incl. differential fuzz):
  attestor quorum bypass via duplicate re-added attester; blacklisted
  spender could move third-party funds via transferFrom; blacklisted AP
  could still issue and redeem; issuance worked during pause; one-step
  ownership transfer could brick control on a typo (now two-step); listed
  SAATHI token exposed dead owner surface (now genuinely ownerless).
- `docs/` — CEX listing pack (whitepaper, tokenomics, internal security
  assessment, proof-of-reserve/AML policies, DD data sheet, legal-memo
  draft). The independent audit and signed legal opinion are external
  deliverables the pack is designed to feed, not self-produced.

## Test history
Phase 1 (core chain):
- Round 1: 31/32 — found real bug: velocity rule fired per-tx, auto-froze the
  treasury during a 2,000-tx burst (legit high-volume accounts would freeze).
  Fix: one velocity alert per window per address.
- Round 2: 38/38 after adding adversarial tests (oracle collusion, ATM drain,
  malformed amounts, compliance leak attempts).
- Round 3: 7/7 edge-case probes clean (self-transfer, unfunded ATM, duplicate
  rounds, stale-reserve mint block + recovery, inventory overrun, rogue claims).

Phase 2 (issuance + exchange):
- Build fix: order units needed a base-scale factor (whole SAATHI vs centi
  ledger units) or prices settled 100x off.
- Round 1: 47/47 with issuance/DEX/sim/training tests.
- Round 2: added fuzz test — 300 random orders/cancels + sim, then strict
  conservation invariants (every paisa in a balance, escrow, stake, ATM,
  or fee pool). Clean.
- Round 3: probe found real bug — wash trading: a trader could self-match
  and print fake volume (dangerous when the pulse trusts volume). Fix:
  self-trade prevention + fraud alert. Final suite: 49/49.

## Honest limitations (prototype, not production)
- NAV drift risk: the ATM buys units at swap-time NAV and the issuer
  settles at settle-time NAV; if NAV falls in between, the pool absorbs
  the gap (that is what the SAATHI insurance fund is for).
- Single-process chain; no p2p, no persistence, no real consensus network.
- Server holds all demo keys (custodial harness pattern).
- Unsold sale inventory stays in escrow (no round-close/refund path).
- Legal: a real token sale to Indian investors triggers securities/VDA rules
  (30% VDA tax, 1% TDS, SEBI/RBI perimeter). This is an engineering prototype,
  not a fundraising vehicle — get counsel before any real raise.
