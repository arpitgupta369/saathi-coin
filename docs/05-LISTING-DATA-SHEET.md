# SAATHI — Exchange Listing Data Sheet & Due-Diligence Answers
### v1.0 — July 2026 · the standard questionnaire, pre-answered

## A. Token facts

| Field | Value |
|---|---|
| Token name | Saathi |
| Ticker | SAATHI |
| Type | ERC-20 (Solidity 0.8.24, no proxy, not upgradeable) |
| Total / max supply | 100,000,000 (fixed at deployment; no mint function) |
| Decimals | 18 |
| Networks | Polygon PoS [address TBD], BSC [address TBD] |
| Source verified | [Polygonscan/BscScan links after deploy] |
| Audit | Internal assessment complete (doc 03); external: [FIRM + LINK when done] |
| Whitepaper | doc 01 / [URL] |
| Website / socials | [FILL] |
| Contact | [NAME, ROLE, EMAIL, TG] |

## B. Standard due-diligence questions — answers

**Q: Who controls the token contract? Can supply be changed?**
Supply is fixed in the constructor; no mint function exists in the
bytecode. Contract ownership (used only in the stablecoin/attestor
contracts) sits with a 2-of-3 Gnosis Safe multisig: [ADDRESS]; signers
are [ROLES, not names publicly]; the deploying EOA retains no roles.

**Q: Is the contract upgradeable / pausable / does it have transfer
taxes or blacklists?**
SAATHI (the listed asset): not upgradeable, not pausable, no taxes, no
blacklist — a plain fixed-supply ERC-20 with burn. The SINR stablecoin
contract (separate, not the listing subject) carries USDT-style pause
and blacklist controls, documented in docs 04 and 07.

**Q: Token distribution and insider unlock schedule?**
See doc 02 §2–3 and §5. Team allocation: zero liquid at TGE,
[12-month cliff — CONFIRM]. All vesting enforced by on-chain escrow.

**Q: What prevents the team from dumping?**
On-chain vesting escrow (inventory leaves team control at round open),
published treasury policy with monthly reports, and LP locks
([LOCKER + LINK] after DEX seeding).

**Q: Circulating supply at listing and how is it calculated?**
[FILL: sale-unlocked + DEX liquidity + MM inventory; excludes team,
insurance, ecosystem, treasury locked balances — addresses listed for
verification.]

**Q: Legal status?**
[ENTITY NAME, JURISDICTION, REG NO]. Legal opinion on non-security
status: [COUNSEL NAME + DATE — REQUIRED, see doc 06 for the draft
memo prepared for counsel]. India: targeted venues are FIU-IND
registered; VDA tax/TDS acknowledged.

**Q: Security process?**
66 automated tests including differential fuzzing; six internally
discovered vulnerabilities fixed pre-deployment with regression tests
(doc 03). External audit [status].

**Q: Proof of reserves (for the stablecoin product)?**
On-chain attestation quorum with minimum-of-reports and 24h staleness
cutoff; issuance is contract-blocked without coverage. Real-time
transparency endpoint + monthly accountant attestation (doc 04).

**Q: Market making / liquidity plan?**
[FILL: MM partner or self-MM commitment, target spread/depth, DEX pool
sizes and lock links.]

**Q: What does the token actually do?**
Validator staking, first-loss insurance staking behind the RWA exit
pool (earns 20% of pool fees), role bonding (attesters/ops), and
governance. Detailed in doc 02 §4.

**Q: User base / traction?**
Society Saathi application suite for housing societies: [FILL current
societies/users/volumes]; DEX volume since [DATE]: [FILL].

## C. Attachments checklist for an application

- [ ] Whitepaper (doc 01, PDF)
- [ ] Tokenomics (doc 02, PDF)
- [ ] Internal security assessment (doc 03) + external audit report
- [ ] Proof-of-reserve policy (doc 04)
- [ ] Legal opinion (external; draft memo = doc 06)
- [ ] AML/CFT policy (doc 07)
- [ ] Certificate of incorporation + director KYC docs
- [ ] Contract addresses + verified source links + multisig address
- [ ] Logo pack (SVG + PNG 200x200/500x500), brand page
- [ ] CoinGecko / CoinMarketCap links
