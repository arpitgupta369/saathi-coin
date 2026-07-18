# SAATHI Tokenomics & Distribution Schedule
### v1.0 — July 2026 · companion to Whitepaper §3–4

## 1. Supply

- **Total supply:** 100,000,000 SAATHI, minted once in the contract
  constructor. **No mint function exists** — supply can only decrease
  (public `burn`).
- Decimals: 18 (EVM deployment). Prototype chain used centi-units; all
  public figures are in whole SAATHI.

## 2. Allocation

| Bucket | % | Tokens | Purpose | Unlock |
|---|---|---|---|---|
| Public sale | 30 | 30,000,000 | App development funding | Per-round vesting (below) |
| Team | 20 | 20,000,000 | Core contributors | [12m cliff + 36m linear — CONFIRM] |
| Ecosystem | 20 | 20,000,000 | Resident rewards, validator incentives, grants | Milestone-gated, published quarterly |
| Insurance fund | 15 | 15,000,000 | First-loss capital behind NAV ATM | Locked; leaves only via slashing events |
| Treasury | 15 | 15,000,000 | Operations, market making, listings | Multisig; monthly transparency report |

## 3. Vesting mechanics (as implemented)

Vesting is enforced by on-chain escrow, not by promises:

- Sale rounds are opened with `(price, cap, cliff, vesting duration)`.
- The round's full inventory moves from the sale wallet into escrow at
  open — the team cannot resell allocated inventory.
- Buyers pay SINR/stablecoin; proceeds go to the treasury wallet; the
  buyer's allocation records `(total, claimed, start)`.
- `claim` releases `total × min(1, (elapsed − cliff)/vesting) − claimed`.
  Nothing is claimable before the cliff; claims are linear afterwards.

### Example seed round (from the working prototype)
- Price ₹2.00 / SAATHI · cap 5,000,000 SAATHI
- ₹4,00,000 purchase → 200,000 SAATHI allocation, fully escrowed,
  claimable linearly post-cliff.

## 4. Value accrual (why the token is not dead weight)

Gas and payments on the network use the stablecoin — SAATHI's value is
not a gas-token story. It accrues from four enforced roles:

1. **Staking yield from real fees:** a share of network fees is
   market-bought and distributed to validator stakers (no inflation —
   supply is fixed).
2. **Insurance spread:** the staked insurance pool earns 20% of NAV ATM
   fees and eats defaults — a clearinghouse-guarantee-fund model. Yield
   scales with RWA exit volume.
3. **Bond demand:** attesters, arbitrators, and ops roles must post
   SAATHI; network growth = locked bond demand.
4. **Governance** over asset listings and parameters.

## 5. Emission & float projection

At TGE: [X]% float = public sale unlocked portion + DEX liquidity +
market-making inventory. Team tokens: zero at TGE. Insurance and
ecosystem buckets do not trade. [FILL after final round structure.]

| Month | Circulating (est.) | Source |
|---|---|---|
| 0 (TGE) | [FILL] | Sale round 1 unlocked + liquidity |
| 6 | [FILL] | Sale vesting |
| 12 | [FILL] | + team cliff ends |
| 24 | [FILL] | Linear completion |

## 6. Treasury & market-making policy

- All treasury movements from the 2-of-3 multisig; monthly report
  published at [URL].
- Market-making inventory is loaned, not sold; loan terms published.
- Buyback policy: [DEFINE — e.g. % of ATM fee revenue during expansion
  regimes only, disclosed on-chain].

## 7. Stablecoin interaction (SINR)

SINR supply is independent of SAATHI (fully reserve-backed, elastic via
AP mint/burn — see Proof-of-Reserve Policy, doc 04). SAATHI's insurance
pool backstops SINR/ATM operations; a depeg-loss event slashes the
insurance pool before any user loss. Parameters: min redemption
₹5,00,000; fee 0.1% (min ₹1,000); contraction regime requires 102%
reserve buffer for new issuance.
