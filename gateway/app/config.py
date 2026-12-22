from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal

STROOPS_PER_UNIT = 10_000_000

# Official Circle Testnet USDC issuer on Stellar Testnet
STELLAR_TESTNET_USDC_ISSUER = "GBBD47IF6LWK7P7MDEVSCWR7DPUWV3NY3DTQEVFL4NAT4AQH3ZLLFLA5"


def stroops_to_stellar_amount(stroops: int) -> str:
    """Convert integer stroops to a 7-decimal Stellar amount string."""
    if stroops < 0:
        raise ValueError("stroops must be non-negative")
    return f"{Decimal(stroops) / Decimal(STROOPS_PER_UNIT):.7f}"


def stellar_amount_to_stroops(amount: str) -> int:
    """Convert a Stellar decimal amount string to integer stroops."""
    dec = Decimal(str(amount))
    if dec < 0:
        raise ValueError("amount must be non-negative")
    return int((dec * Decimal(STROOPS_PER_UNIT)).to_integral_exact())


@dataclass(frozen=True)
class GatewaySettings:
    network: str = os.getenv("ORBITPAY_NETWORK", "testnet")
    network_passphrase: str = os.getenv(
        "ORBITPAY_NETWORK_PASSPHRASE",
        "Test SDF Network ; September 2015",
    )
    horizon_url: str = os.getenv(
        "ORBITPAY_HORIZON_URL",
        "https://horizon-testnet.stellar.org",
    )
    soroban_rpc_url: str = os.getenv(
        "ORBITPAY_SOROBAN_RPC_URL",
        "https://soroban-testnet.stellar.org",
    )
    # Default provider destination (overridden dynamically from deployments/testnet_proof.json if present)
    provider_destination: str = os.getenv(
        "ORBITPAY_PROVIDER_DESTINATION",
        "GAAZI4TCR3TY5OJHCTJC2A4QSY6CJWJH5IAJTGKIN2ER7LBNVKOCCWN7",
    )
    soroban_escrow_contract: str = os.getenv(
        "ORBITPAY_ESCROW_CONTRACT",
        "SOROBAN_ORBIT_ESCROW_V1_TESTNET",
    )
    usdc_issuer: str = os.getenv(
        "ORBITPAY_USDC_ISSUER",
        STELLAR_TESTNET_USDC_ISSUER,
    )
    challenge_ttl_seconds: int = int(os.getenv("ORBITPAY_CHALLENGE_TTL", "300"))
