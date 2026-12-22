from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

from stellar_sdk import Keypair
from stellar_sdk.exceptions import BadSignatureError, Ed25519PublicKeyInvalidError


def canonical_sha256(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest over canonical JSON or bytes."""
    if isinstance(payload, (bytes, bytearray)):
        raw = bytes(payload)
    elif isinstance(payload, str):
        raw = payload.encode("utf-8")
    else:
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def generate_memo_nonce(prefix: str = "op402") -> str:
    """Generate a Stellar MemoText-safe (<= 28 bytes) unique challenge nonce."""
    # Stellar MemoText max length is 28 ASCII bytes. "op402-" (6) + 16 hex chars = 22 bytes.
    token = secrets.token_hex(8)
    nonce = f"{prefix}-{token}"
    if len(nonce.encode("utf-8")) > 28:
        raise ValueError("Memo nonce exceeds Stellar MemoText 28-byte limit")
    return nonce


def build_agent_auth_message(tx_hash: str, memo_nonce: str, endpoint: str) -> bytes:
    """Canonical signing payload binding an Ed25519 agent identity to a 402 payment retry."""
    return f"orbitpay-x402:{tx_hash}:{memo_nonce}:{endpoint}".encode("utf-8")


def sign_agent_request(keypair: Keypair, tx_hash: str, memo_nonce: str, endpoint: str) -> str:
    """Sign a payment retry proof with a Stellar Ed25519 keypair, returning base64 signature."""
    msg = build_agent_auth_message(tx_hash, memo_nonce, endpoint)
    sig = keypair.sign(msg)
    return base64.b64encode(sig).decode("ascii")


def verify_agent_request(
    public_key: str,
    signature_b64: str,
    tx_hash: str,
    memo_nonce: str,
    endpoint: str,
) -> bool:
    """Verify an Ed25519 agent request signature against the payer's Stellar public key."""
    try:
        kp = Keypair.from_public_key(public_key)
        raw_sig = base64.b64decode(signature_b64, validate=True)
        msg = build_agent_auth_message(tx_hash, memo_nonce, endpoint)
        kp.verify(msg, raw_sig)
        return True
    except (BadSignatureError, Ed25519PublicKeyInvalidError, ValueError, TypeError):
        return False
