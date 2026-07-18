# Getting SAATHI listed on exchanges — the actual process

Two very different tracks. DEX listing is permissionless and takes an
afternoon. CEX listing is a business-development process that takes
months. Do them in this order.

## Track 1: DEX listing (permissionless — you just do it)

No application, no approval. On the chain where you deployed:

1. Deploy the token (see DEPLOY.md), verify the source on the chain's
   explorer (Etherscan/Polygonscan "Verify & Publish" — unverified
   contracts look like scams and aggregators skip them).
2. Create a liquidity pool on the chain's main DEX (Uniswap on
   Ethereum/Base/Arbitrum, PancakeSwap on BSC, QuickSwap on Polygon,
   Raydium/Orca on Solana). Pair SAATHI against USDT or USDC. Seed both
   sides — the pool IS the market: e.g. 1,00,000 SAATHI + equivalent USDT
   sets your opening price and depth.
3. Lock the LP tokens (Unicrypt/Team.Finance, 6-12 months). Unlocked
   liquidity screams rug-pull; every screener flags it.
4. Apply to the trackers (free, form-based, needs live volume):
   - CoinGecko: gecko.com listing form — contract address, logo, links,
     proof of team. 3-7 days review.
   - CoinMarketCap: same idea, stricter volume requirements.
   Being on these makes the token visible in every wallet and portfolio app.

Cost: gas + the liquidity you seed (this is your money, recoverable).
Time: 1 day + tracker review.

## Track 2: CEX listing (application + due diligence + money)

What every centralized exchange asks for, roughly in order:

1. **Legal entity + legal opinion.** A company (commonly FZCO in Dubai,
   Foundation in Cayman/Panama, or an Indian Pvt Ltd for domestic-only)
   and a lawyer's opinion that the token is not an unregistered security
   in the exchange's jurisdictions. This is the first document every
   listing team requests.
2. **Listing application.** Standard web forms: Binance/KuCoin/Gate/
   MEXC/Bybit/CoinDCX all have them. You submit: whitepaper, tokenomics
   (supply, allocations, vesting — the crowdsale module's numbers),
   audit report, team KYC, community metrics, existing volume (your DEX
   track record is the evidence).
3. **Smart-contract audit.** CertiK, Hacken, OpenZeppelin, SlowMist.
   $8k-$40k. Non-negotiable for any serious exchange.
4. **Due-diligence questionnaire.** Who controls the mint keys (answer:
   a multisig), proof-of-reserve for the stablecoin (your attestor +
   transparency API is exactly this), blacklist/freeze capability
   (built), fraud monitoring (built). Our whole build maps onto this
   questionnaire.
5. **Listing fee + market-making commitment.** Tier-2/3 exchanges:
   $10k-$100k listing fee, plus you must guarantee order-book depth —
   either hire a market maker (Wintermute, GSR, Flowdesk; they take a
   retainer + token loan) or run your own bots. Top-tier (Binance,
   Coinbase) charge no fee but list on merit/volume only.
6. **Technical integration.** For a standard ERC-20 this is trivial on
   their side — another reason to deploy on EVM chains first. A coin on
   your own custom chain (the Python prototype) would require the
   exchange to run your node — near-impossible ask; this is exactly why
   the public token must live on established chains.
7. **Announcement + launch obligations.** Coordinated announcement,
   deposit window before trading, sometimes airdrop/trading-competition
   marketing budget.

Timeline: 2-6 months per exchange. Start with Indian + tier-2 global,
use volume there to apply upward.

## India-specific requirements (SINR especially)

- Exchanges must be FIU-IND registered (CoinDCX, Mudrex, CoinSwitch,
  ZebPay are; list there for INR pairs).
- Virtual Digital Asset rules: 30% tax on gains, 1% TDS on transfers —
  exchanges handle TDS but your app integration must report correctly.
- An INR-pegged stablecoin touching real deposits sits near RBI's
  payments perimeter — get Indian counsel before SINR goes public.
  SAATHI (utility token) is the easier first listing; SINR public
  issuance is a regulated-entity play.

## Realistic sequencing for this project

1. Testnet deploys (free, this week) -> 2. Polygon + BSC mainnet with
small locked liquidity -> 3. CoinGecko/CMC -> 4. Audit -> 5. Indian
FIU-registered CEX application for SAATHI/INR -> 6. Tier-2 global CEX ->
7. SINR only after legal structure exists.
