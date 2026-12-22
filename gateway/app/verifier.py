from __future__ import annotations

import threading
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from .config import (
    GatewaySettings,
    stellar_amount_to_stroops,
    stroops_to_stellar_amount,
)
from .crypto import canonical_sha256, generate_memo_nonce, verify_agent_request
from .models import AssetCode, PaymentVerificationResult, X402Challenge


HorizonFetcher = Callable[[str], Awaitable[dict[str, Any]]]


class PaymentVerificationError(Exception):
    """Raised when a Stellar x402 payment proof fails cryptographic or ledger validation."""

    def __init__(self, code: str, message: str, status_code: int = 403) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class HorizonPaymentVerifier:
    """Issues HTTP 402 challenges and verifies Stellar Testnet/Mainnet payments with replay protection."""

    def __init__(
        self,
        settings: GatewaySettings | None = None,
        horizon_fetcher: HorizonFetcher | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self.settings = settings or GatewaySettings()
        self._fetcher = horizon_fetcher or self._default_horizon_fetch
        self._clock = clock or time.time
        self._lock = threading.Lock()
        self._challenges: dict[str, X402Challenge] = {}
        self._consumed_nonces: set[str] = set()
        self._consumed_tx_hashes: set[str] = set()

    async def _default_horizon_fetch(self, path: str) -> dict[str, Any]:
        url = f"{self.settings.horizon_url.rstrip('/')}/{path.lstrip('/')}"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url)
            if resp.status_code == 404:
                raise PaymentVerificationError(
                    "TX_NOT_FOUND",
                    f"Transaction not found on Stellar Horizon ({self.settings.network})",
                    status_code=402,
                )
            if resp.status_code >= 400:
                raise PaymentVerificationError(
                    "HORIZON_ERROR",
                    f"Horizon returned HTTP {resp.status_code}",
                    status_code=502,
                )
            return resp.json()

    def issue_challenge(
        self,
        endpoint: str,
        price_stroops: int,
        asset: AssetCode = "XLM",
        destination: str | None = None,
    ) -> X402Challenge:
        if price_stroops <= 0:
            raise ValueError("price_stroops must be strictly positive")

        now = int(self._clock())
        expires_at = now + self.settings.challenge_ttl_seconds
        memo_nonce = generate_memo_nonce()
        dest = destination or self.settings.provider_destination
        asset_issuer = self.settings.usdc_issuer if asset == "USDC" else None
        price_amount = stroops_to_stellar_amount(price_stroops)

        challenge_payload = {
            "network": self.settings.network,
            "destination": dest,
            "asset": asset,
            "asset_issuer": asset_issuer,
            "price_stroops": price_stroops,
            "memo_nonce": memo_nonce,
            "soroban_escrow": self.settings.soroban_escrow_contract,
            "endpoint": endpoint,
            "expires_at": expires_at,
        }
        challenge_hash = canonical_sha256(challenge_payload)

        challenge = X402Challenge(
            network=self.settings.network,
            destination=dest,
            asset=asset,
            asset_issuer=asset_issuer,
            price_stroops=price_stroops,
            price_amount=price_amount,
            memo_nonce=memo_nonce,
            soroban_escrow=self.settings.soroban_escrow_contract,
            endpoint=endpoint,
            expires_at=expires_at,
            challenge_hash=challenge_hash,
        )

        with self._lock:
            self._challenges[memo_nonce] = challenge
        return challenge

    def get_challenge(self, memo_nonce: str) -> X402Challenge | None:
        with self._lock:
            return self._challenges.get(memo_nonce)

    async def verify_payment(
        self,
        *,
        tx_hash: str,
        memo_nonce: str,
        endpoint: str,
        expected_price_stroops: int,
        expected_asset: AssetCode,
        agent_public_key: str | None = None,
        agent_signature: str | None = None,
    ) -> PaymentVerificationResult:
        normalized_tx = tx_hash.strip().lower()
        if len(normalized_tx) != 64 or any(c not in "0123456789abcdef" for c in normalized_tx):
            raise PaymentVerificationError(
                "INVALID_TX_HASH",
                "X-Stellar-Tx-Hash must be a 64-character hex Stellar transaction hash",
                status_code=400,
            )

        with self._lock:
            if normalized_tx in self._consumed_tx_hashes:
                raise PaymentVerificationError(
                    "REPLAY_TX_HASH",
                    f"Transaction {normalized_tx} has already been redeemed",
                    status_code=403,
                )
            if memo_nonce in self._consumed_nonces:
                raise PaymentVerificationError(
                    "REPLAY_NONCE",
                    f"Challenge nonce {memo_nonce} has already been consumed",
                    status_code=403,
                )
            challenge = self._challenges.get(memo_nonce)

        if challenge is None:
            raise PaymentVerificationError(
                "UNKNOWN_CHALLENGE",
                f"Challenge nonce {memo_nonce} was not issued by this gateway",
                status_code=403,
            )

        now = int(self._clock())
        if now > challenge.expires_at:
            raise PaymentVerificationError(
                "CHALLENGE_EXPIRED",
                f"Challenge nonce {memo_nonce} expired at {challenge.expires_at}",
                status_code=402,
            )

        if challenge.endpoint != endpoint:
            raise PaymentVerificationError(
                "ENDPOINT_MISMATCH",
                f"Challenge was issued for {challenge.endpoint}, not {endpoint}",
                status_code=403,
            )

        if challenge.asset != expected_asset or challenge.price_stroops != expected_price_stroops:
            raise PaymentVerificationError(
                "TERMS_MISMATCH",
                "Challenge terms do not match route pricing",
                status_code=403,
            )

        # Optional (and recommended) Ed25519 agent signature verification before hitting Horizon
        if agent_signature is not None or agent_public_key is not None:
            if not agent_public_key or not agent_signature:
                raise PaymentVerificationError(
                    "INCOMPLETE_AGENT_SIGNATURE",
                    "Both X-Agent-Public-Key and X-Agent-Signature are required when signing",
                    status_code=403,
                )
            if not verify_agent_request(
                public_key=agent_public_key,
                signature_b64=agent_signature,
                tx_hash=normalized_tx,
                memo_nonce=memo_nonce,
                endpoint=endpoint,
            ):
                raise PaymentVerificationError(
                    "INVALID_AGENT_SIGNATURE",
                    "Ed25519 X-Agent-Signature verification failed",
                    status_code=403,
                )

        # Fetch transaction & operations from Stellar Horizon
        tx_data = await self._fetcher(f"transactions/{normalized_tx}")
        if not tx_data.get("successful", False):
            raise PaymentVerificationError(
                "TX_FAILED",
                "Stellar transaction did not succeed on-ledger",
                status_code=403,
            )

        tx_memo = tx_data.get("memo")
        if tx_memo != memo_nonce:
            raise PaymentVerificationError(
                "MEMO_MISMATCH",
                f"On-chain memo '{tx_memo}' does not match challenge nonce '{memo_nonce}'",
                status_code=403,
            )

        source_account = str(tx_data.get("source_account", ""))
        if agent_public_key and source_account and agent_public_key != source_account:
            raise PaymentVerificationError(
                "PAYER_SIGNER_MISMATCH",
                "X-Agent-Public-Key does not match the Stellar transaction source_account",
                status_code=403,
            )

        ops_data = await self._fetcher(f"transactions/{normalized_tx}/operations")
        records = ops_data.get("_embedded", {}).get("records", [])

        matched_stroops = 0
        for op in records:
            op_type = op.get("type")
            if op_type not in ("payment", "path_payment_strict_receive", "path_payment_strict_send"):
                continue
            if op.get("to") != challenge.destination:
                continue
            if not self._matches_asset(op, expected_asset, challenge.asset_issuer):
                continue
            amount_str = op.get("amount")
            if amount_str is None:
                continue
            matched_stroops += stellar_amount_to_stroops(str(amount_str))

        if matched_stroops < expected_price_stroops:
            raise PaymentVerificationError(
                "INSUFFICIENT_PAYMENT",
                (
                    f"Verified payment of {matched_stroops} stroops to {challenge.destination} "
                    f"is less than required {expected_price_stroops} stroops ({expected_asset})"
                ),
                status_code=402,
            )

        # Atomically mark nonce & tx hash as consumed to prevent concurrent replay races
        with self._lock:
            if normalized_tx in self._consumed_tx_hashes:
                raise PaymentVerificationError(
                    "REPLAY_TX_HASH",
                    f"Transaction {normalized_tx} has already been redeemed",
                    status_code=403,
                )
            if memo_nonce in self._consumed_nonces:
                raise PaymentVerificationError(
                    "REPLAY_NONCE",
                    f"Challenge nonce {memo_nonce} has already been consumed",
                    status_code=403,
                )
            self._consumed_tx_hashes.add(normalized_tx)
            self._consumed_nonces.add(memo_nonce)

        explorer_base = (
            "https://stellar.expert/explorer/testnet/tx"
            if self.settings.network == "testnet"
            else "https://stellar.expert/explorer/public/tx"
        )
        return PaymentVerificationResult(
            verified=True,
            tx_hash=normalized_tx,
            memo_nonce=memo_nonce,
            source_account=source_account,
            destination=challenge.destination,
            asset=expected_asset,
            amount_stroops=matched_stroops,
            ledger=tx_data.get("ledger"),
            created_at=tx_data.get("created_at"),
            explorer_url=f"{explorer_base}/{normalized_tx}",
        )

    @staticmethod
    def _matches_asset(
        op: dict[str, Any],
        expected_asset: AssetCode,
        expected_issuer: str | None,
    ) -> bool:
        if expected_asset == "XLM":
            return op.get("asset_type") == "native"
        return (
            op.get("asset_type") in ("credit_alphanum4", "credit_alphanum12")
            and op.get("asset_code") == expected_asset
            and (expected_issuer is None or op.get("asset_issuer") == expected_issuer)
        )
