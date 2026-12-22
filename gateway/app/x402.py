from __future__ import annotations

import functools
import inspect
import time
from collections.abc import Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse

from .models import AssetCode, X402Challenge
from .verifier import HorizonPaymentVerifier, PaymentVerificationError


def challenge_to_headers(challenge: X402Challenge) -> dict[str, str]:
    """Encode an X402Challenge into standard OrbitPay HTTP 402 response headers."""
    headers = {
        "X-Stellar-Payment-Network": challenge.network,
        "X-Stellar-Destination": challenge.destination,
        "X-Stellar-Asset": challenge.asset,
        "X-Stellar-Amount-Stroops": str(challenge.price_stroops),
        "X-Stellar-Amount": challenge.price_amount,
        "X-Stellar-Memo-Nonce": challenge.memo_nonce,
        "X-Soroban-Escrow": challenge.soroban_escrow,
        "X-OrbitPay-Challenge-Expires": str(challenge.expires_at),
        "X-OrbitPay-Challenge-Hash": challenge.challenge_hash,
        "Cache-Control": "no-store",
    }
    if challenge.asset_issuer:
        headers["X-Stellar-Asset-Issuer"] = challenge.asset_issuer
    return headers


def require_stellar_x402(
    *,
    price_stroops: int,
    asset: AssetCode = "XLM",
    verifier_getter: Callable[[Request], HorizonPaymentVerifier] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    FastAPI route decorator enforcing Stellar HTTP 402 Payment Required challenges.

    - Without `X-Stellar-Tx-Hash` + `X-Stellar-Memo-Nonce`, returns HTTP 402 with
      machine-readable payment headers and JSON challenge body.
    - With payment proof headers, verifies the Stellar transaction on Horizon with
      replay protection and optional Ed25519 signature checks, populates
      `request.state.x402_payment`, and executes the protected AI/MCP tool handler.
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(func)
        if "request" not in sig.parameters:
            raise TypeError(
                f"@require_stellar_x402 handler '{func.__name__}' must accept a `request: Request` parameter"
            )

        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            request: Request | None = kwargs.get("request")
            if request is None:
                for arg in args:
                    if isinstance(arg, Request):
                        request = arg
                        break
            if request is None:
                raise RuntimeError("FastAPI Request object not found in route invocation")

            verifier = (
                verifier_getter(request)
                if verifier_getter is not None
                else request.app.state.x402_verifier
            )
            endpoint = request.url.path

            tx_hash = request.headers.get("X-Stellar-Tx-Hash")
            memo_nonce = request.headers.get("X-Stellar-Memo-Nonce")

            if not tx_hash or not memo_nonce:
                challenge = verifier.issue_challenge(
                    endpoint=endpoint,
                    price_stroops=price_stroops,
                    asset=asset,
                )
                return JSONResponse(
                    status_code=402,
                    content={
                        "error": "payment_required",
                        "message": (
                            f"Pay {challenge.price_amount} {challenge.asset} "
                            f"({challenge.price_stroops} stroops) on Stellar {challenge.network} "
                            f"with memo '{challenge.memo_nonce}' and retry with X-Stellar-Tx-Hash."
                        ),
                        "challenge": challenge.model_dump(),
                    },
                    headers=challenge_to_headers(challenge),
                )

            t0 = time.perf_counter()
            try:
                verification = await verifier.verify_payment(
                    tx_hash=tx_hash,
                    memo_nonce=memo_nonce,
                    endpoint=endpoint,
                    expected_price_stroops=price_stroops,
                    expected_asset=asset,
                    agent_public_key=request.headers.get("X-Agent-Public-Key"),
                    agent_signature=request.headers.get("X-Agent-Signature"),
                )
            except PaymentVerificationError as exc:
                return JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "error": exc.code.lower(),
                        "code": exc.code,
                        "message": exc.message,
                    },
                )

            request.state.x402_payment = verification
            request.state.x402_verify_ms = int((time.perf_counter() - t0) * 1000)

            if inspect.iscoroutinefunction(func):
                return await func(*args, **kwargs)
            return func(*args, **kwargs)

        return wrapper

    return decorator
