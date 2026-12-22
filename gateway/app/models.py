from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


AssetCode = Literal["XLM", "USDC"]


class X402Challenge(BaseModel):
    protocol: str = "orbitpay-x402/v1"
    network: str = "testnet"
    destination: str
    asset: AssetCode = "XLM"
    asset_issuer: str | None = None
    price_stroops: int = Field(gt=0)
    price_amount: str
    memo_nonce: str
    soroban_escrow: str
    endpoint: str
    expires_at: int
    challenge_hash: str


class PaymentVerificationResult(BaseModel):
    verified: bool
    tx_hash: str
    memo_nonce: str
    source_account: str
    destination: str
    asset: AssetCode
    amount_stroops: int
    ledger: int | None = None
    created_at: str | None = None
    explorer_url: str
    reason: str | None = None


class ToolExecutionReceipt(BaseModel):
    protocol: str = "orbitpay-x402/v1"
    tool: str
    tx_hash: str
    memo_nonce: str
    payer: str
    provider: str
    asset: AssetCode
    paid_stroops: int
    paid_amount: str
    task_hash: str
    output_hash: str
    explorer_url: str
    finality_ms: int
    result: dict[str, Any]
