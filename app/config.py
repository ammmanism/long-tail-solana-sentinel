from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Plug directly into your local llm-gateway OR NVIDIA NIM / OpenAI
    llm_base_url: str = "https://integrate.api.nvidia.com/v1"
    llm_api_key: str = ""
    llm_model: str = "meta/llama-3.3-70b-instruct"

    # CoinGecko API (supports both free Demo API and Analyst Pro key)
    coingecko_api_key: str = ""
    coingecko_is_pro: bool = False

    # Solana + Jupiter (swap API). NOTE: legacy quote-api.jup.ag/v6 is DNS-dead
    # (verified 2026-12-14); api.jup.ag/swap/v1/quote is the live host.
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"
    jupiter_quote_url: str = "https://api.jup.ag/swap/v1/quote"
    jupiter_api_key: str = ""
    default_wallet_pubkey: str = "vines1vzrYbzLMRdu58ou5XTby4qAqVRLmqo36ZGPTg"

    # Hard Non-LLM Capital Safety Guardrails
    dry_run: bool = True
    max_trade_usdc: float = 100.0
    max_slippage_bps: int = 100        # 1.00%
    max_price_impact_pct: float = 2.0  # 2.00%
    max_24h_volatility_pct: float = 18.0
    min_24h_volume_usd: float = 1_000_000.0
    max_fdv_to_mcap: float = 4.0       # Blocks heavily dilutive low-float traps


# Verified Solana Mainnet SPL Token Mints + CoinGecko IDs (Core + Long Tail)
SOLANA_UNIVERSE = {
    "SOL":  {"mint": "So11111111111111111111111111111111111111112",  "decimals": 9, "cg_id": "solana"},
    "USDC": {"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "decimals": 6, "cg_id": "usd-coin"},
    "JUP":  {"mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN",  "decimals": 6, "cg_id": "jupiter-exchange-solana"},
    "RAY":  {"mint": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", "decimals": 6, "cg_id": "raydium"},
    "PYTH": {"mint": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3", "decimals": 6, "cg_id": "pyth-network"},
    "JTO":  {"mint": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL",  "decimals": 9, "cg_id": "jito-governance-token"},
    "BONK": {"mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "decimals": 5, "cg_id": "bonk"},
    "WIF":  {"mint": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm", "decimals": 6, "cg_id": "dogwifcoin"},
    "RENDER": {"mint": "rndrizKT3MK1iimdxRdWabcF7Zg7AR5T4nud4EkHBof", "decimals": 8, "cg_id": "render-token"},
    "HNT":  {"mint": "hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux",  "decimals": 8, "cg_id": "helium"},
    "ORCA": {"mint": "orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE",  "decimals": 6, "cg_id": "orca"},
    "DRIFT": {"mint": "DriFtupJYLTosbwoN8koMbEYSx54aFAVLddWsbksjwg7", "decimals": 6, "cg_id": "drift-protocol"},
}

settings = Settings()
