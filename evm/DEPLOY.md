# Deploying SAATHI + SINR on every blockchain

The suite in `SaathiSuite.sol` deploys **unchanged** on every EVM chain.
Non-EVM chains each have their own token standard — matrix below.

## 1. EVM chains (one codebase, ~90% of the market)

Covers: Ethereum, Polygon PoS, BNB Smart Chain, Arbitrum One, Base,
Optimism, Avalanche C-Chain, Linea, and all EVM testnets.

Deploy order (same on every chain):
1. `ReserveAttestor(quorum=2)` -> note address
2. `SaathiToken(treasury=<your multisig>)`
3. `SINRStable(attestor=<step 1 address>)`
4. `attestor.setAttester(<auditor wallet 1>, true)` (x N)
5. `sinr.setAP(<exchange treasury wallet>, true)`
6. Transfer ownership of all three to a multisig (Safe). Never keep
   ownership on a single hot key.

Easiest deploy path (no local tooling): open remix.ethereum.org, paste
SaathiSuite.sol, compile with 0.8.24, connect MetaMask to the target
network, deploy the three contracts in the order above.

Recommended first targets (cheap gas, real users):
- Polygon Amoy testnet -> Polygon PoS mainnet
- BSC testnet -> BSC mainnet

Faucets for testnet gas: faucet.polygon.technology, bnbchain.org/faucet.

## 2. Solana (SPL token — no code needed)

Solana tokens are created by the token program, not custom contracts.
Use token-2022 to get USDT-style controls (freeze = blacklist analog):

```bash
solana-keygen new -o treasury.json
solana config set --url https://api.devnet.solana.com
solana airdrop 2

# SAATHI: 9 decimals, fixed supply
spl-token --program-2022 create-token --decimals 9
spl-token create-account <SAATHI_MINT>
spl-token mint <SAATHI_MINT> 100000000
spl-token authorize <SAATHI_MINT> mint --disable   # fix the supply forever

# SINR: 2 decimals, keep mint authority (issuance) + freeze (blacklist)
spl-token --program-2022 create-token --decimals 2 --enable-freeze
```

Metadata (name/logo shown in wallets): use Metaplex `metaboss` or
token-2022's metadata extension. Freeze a bad actor's account:
`spl-token freeze <ACCOUNT>` — that is the blacklist.

## 3. Non-EVM matrix

| Chain | Standard | What it takes |
|---|---|---|
| Tron | TRC-20 | Same Solidity, deploy via TronIDE (USDT's biggest chain) |
| Solana | SPL / token-2022 | Commands above, no code |
| TON | Jetton | Port to FunC/Tact (~200 lines), Jetton standard wallet |
| Aptos / Sui | Move coin | Port to Move; `managed_coin` covers SAATHI as-is |
| Cardano | Native asset | No code: mint via `cardano-cli`, policy script for rules |
| Near | NEP-141 | Rust contract port |

## 4. Bridging (one supply across chains)

Deploying independently on N chains gives N separate supplies — fine to
start. To unify later: lock-and-mint bridge (Wormhole, LayerZero OFT, or
Chainlink CCIP). CCIP fits this project's design: the home chain holds
the canonical supply, remote chains hold burn/mint wrappers.

## 5. Testnet-first rule

Deploy each contract to the chain's testnet, run the full flow (attest ->
issue -> transfer -> redeem -> blacklist), only then mainnet. Mainnet
deployment costs are just gas: ~$5-50 on L2s/sidechains, more on Ethereum.

SECURITY: before any mainnet deploy with real money, get a professional
audit (Hacken, CertiK, OpenZeppelin). The local tests here catch logic
bugs, not economic exploits or chain-specific quirks.
