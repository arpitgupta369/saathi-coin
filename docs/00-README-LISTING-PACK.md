# SAATHI — CEX Listing Document Pack

Generated 11 July 2026. All figures trace to the built-and-tested
prototype and contract suite in this repository.

## What's here (self-produced — ready to use/finalize)

| # | Document | Status |
|---|---|---|
| 01 | Whitepaper | Draft complete; fill [PLACEHOLDERS] |
| 02 | Tokenomics & distribution | Draft complete; confirm vesting numbers |
| 03 | Internal security assessment | Complete (reflects real test results) |
| 04 | Proof-of-reserve policy (SINR) | Draft complete; fill bank/attester names |
| 05 | Listing data sheet & DD answers | Draft complete; fill deploy addresses |
| 06 | Legal memo *for counsel* | Complete as a counsel brief |
| 07 | AML/CFT & sanctions policy | Draft complete; compliance officer to finalize |

## What CANNOT be self-made (must be bought/commissioned — do not fake)

| Document | Who must produce it | Why it can't be self-made |
|---|---|---|
| **Independent audit report** | Hacken / CertiK / SlowMist / OpenZeppelin | Exchanges verify directly with the firm; a self-written "audit" is fraud. Doc 03 is the auditor's starting input, not a substitute. |
| **Legal opinion letter** | Licensed counsel in each jurisdiction | Only a qualified lawyer's signed opinion is accepted. Doc 06 is the brief you hand them. |
| **Monthly reserve attestation** | Independent accounting firm | Must be an outside attestor reconciling real bank statements. |
| **Certificate of incorporation, KYC** | Company registry / your directors | Legal facts about a real entity. |

## How to use this pack

1. Fill every [PLACEHOLDER] / [FILL] / [CONFIRM] — especially entity
   name, deployed contract addresses, multisig address, bank/attester
   names, and final vesting numbers.
2. Deploy contracts (see ../evm/DEPLOY.md), verify source, move
   ownership to a multisig — then paste the real addresses into docs 01
   and 05.
3. Commission the independent audit; attach its report alongside doc 03.
4. Give doc 06 to counsel; attach their signed opinion.
5. Appoint a Compliance Officer; finalize doc 07 for board adoption.
6. Convert 01, 02, 05 to branded PDFs for submission.
7. Submit via each exchange's listing form (see ../evm/EXCHANGE-LISTING.md).

## Integrity note

These documents describe what was actually built and tested. They do NOT
claim an independent audit exists, do NOT claim regulatory approval, and
do NOT promise profit. Keep them that way — false claims in a listing
application are how projects get permanently banned by exchanges and
regulators.
