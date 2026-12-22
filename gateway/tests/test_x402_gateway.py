from __future__ import annotations

import hashlib
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from stellar_sdk import Keypair

from gateway.app.agent_client import (
    AgentBuyerClient,
    BudgetExceededError,
    BudgetGuardrail,
    PolicyViolationError,
)
from gateway.app.config import (
    STELLAR_TESTNET_USDC_ISSUER,
    GatewaySettings,
    stellar_amount_to_stroops,
    stroops_to_stellar_amount,
)
from gateway.app.crypto import (
    canonical_sha256,
    generate_memo_nonce,
    sign_agent_request,
    verify_agent_request,
)
from gateway.app.main import create_app
from gateway.app.verifier import HorizonPaymentVerifier, PaymentVerificationError


def make_tx_hash(seed: str) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


class FakeHorizon:
    """Deterministic in-memory Horizon Testnet mock for payment verification tests."""

    def __init__(self) -> None:
        self.txs: dict[str, dict[str, Any]] = {}
        self.ops: dict[str, list[dict[str, Any]]] = {}

    def register_tx(
        self,
        *,
        tx_hash: str,
        source_account: str,
        memo: str,
        destination: str,
        amount: str,
        asset_type: str = "native",
        asset_code: str | None = None,
        asset_issuer: str | None = None,
        successful: bool = True,
        op_type: str = "payment",
        extra_ops: list[dict[str, Any]] | None = None,
    ) -> None:
        self.txs[tx_hash] = {
            "id": tx_hash,
            "hash": tx_hash,
            "successful": successful,
            "ledger": 1234567,
            "created_at": "2026-12-22T12:00:00Z",
            "source_account": source_account,
            "memo_type": "text",
            "memo": memo,
        }
        primary_op: dict[str, Any] = {
            "type": op_type,
            "from": source_account,
            "to": destination,
            "amount": amount,
            "asset_type": asset_type,
        }
        if asset_code:
            primary_op["asset_code"] = asset_code
        if asset_issuer:
            primary_op["asset_issuer"] = asset_issuer
        ops_list = [primary_op]
        if extra_ops:
            ops_list.extend(extra_ops)
        self.ops[tx_hash] = ops_list

    async def fetch(self, path: str) -> dict[str, Any]:
        parts = path.strip("/").split("/")
        if len(parts) == 2 and parts[0] == "transactions":
            tx_hash = parts[1]
            if tx_hash not in self.txs:
                raise PaymentVerificationError("TX_NOT_FOUND", "Not found on Horizon", 402)
            return self.txs[tx_hash]
        if len(parts) == 3 and parts[0] == "transactions" and parts[2] == "operations":
            tx_hash = parts[1]
            if tx_hash not in self.ops:
                raise PaymentVerificationError("TX_NOT_FOUND", "Ops not found", 402)
            return {"_embedded": {"records": self.ops[tx_hash]}}
        raise PaymentVerificationError("HORIZON_ERROR", f"Unexpected path {path}", 502)


class ManualClock:
    def __init__(self, start: float = 1_766_400_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def provider_kp() -> Keypair:
    return Keypair.random()


@pytest.fixture
def buyer_kp() -> Keypair:
    return Keypair.random()


@pytest.fixture
def fake_horizon() -> FakeHorizon:
    return FakeHorizon()


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock()


@pytest.fixture
def test_env(provider_kp: Keypair, fake_horizon: FakeHorizon, clock: ManualClock):
    settings = GatewaySettings(
        network="testnet",
        provider_destination=provider_kp.public_key,
        soroban_escrow_contract="CORBITESCROWTESTNET0000000000000000000000000000000000001",
        challenge_ttl_seconds=120,
    )
    verifier = HorizonPaymentVerifier(
        settings=settings,
        horizon_fetcher=fake_horizon.fetch,
        clock=clock,
    )
    app = create_app(settings=settings, verifier=verifier)
    client = TestClient(app)
    return client, verifier, settings


# ---------------------------------------------------------------------------
# 1. Config & Cryptography Tests
# ---------------------------------------------------------------------------


def test_stroops_conversion_roundtrip() -> None:
    assert stroops_to_stellar_amount(1_000_000) == "0.1000000"
    assert stroops_to_stellar_amount(10_000_000) == "1.0000000"
    assert stroops_to_stellar_amount(1) == "0.0000001"
    assert stellar_amount_to_stroops("0.1000000") == 1_000_000
    assert stellar_amount_to_stroops("2.5") == 25_000_000


def test_stroops_negative_rejected() -> None:
    with pytest.raises(ValueError):
        stroops_to_stellar_amount(-1)
    with pytest.raises(ValueError):
        stellar_amount_to_stroops("-0.5")


def test_canonical_sha256_is_order_independent() -> None:
    h1 = canonical_sha256({"b": 2, "a": 1, "nested": {"y": True, "x": False}})
    h2 = canonical_sha256({"nested": {"x": False, "y": True}, "a": 1, "b": 2})
    assert h1 == h2
    assert len(h1) == 64


def test_memo_nonce_length_and_uniqueness() -> None:
    nonces = {generate_memo_nonce() for _ in range(50)}
    assert len(nonces) == 50
    for n in nonces:
        assert n.startswith("op402-")
        assert len(n.encode("utf-8")) <= 28


def test_ed25519_agent_request_signature_roundtrip(buyer_kp: Keypair) -> None:
    tx_hash = make_tx_hash("sig-ok")
    sig = sign_agent_request(buyer_kp, tx_hash, "op402-abcdef0123456789", "/v1/tools/market-intel")
    assert verify_agent_request(
        buyer_kp.public_key, sig, tx_hash, "op402-abcdef0123456789", "/v1/tools/market-intel"
    )


def test_ed25519_agent_signature_rejects_tampered_endpoint_or_key(buyer_kp: Keypair) -> None:
    tx_hash = make_tx_hash("sig-tamper")
    other_kp = Keypair.random()
    sig = sign_agent_request(buyer_kp, tx_hash, "op402-1111222233334444", "/v1/tools/market-intel")
    assert not verify_agent_request(
        buyer_kp.public_key, sig, tx_hash, "op402-1111222233334444", "/v1/tools/soroban-audit"
    )
    assert not verify_agent_request(
        other_kp.public_key, sig, tx_hash, "op402-1111222233334444", "/v1/tools/market-intel"
    )
    assert not verify_agent_request("INVALID_KEY", sig, tx_hash, "op402-1111222233334444", "/v1/tools/market-intel")


# ---------------------------------------------------------------------------
# 2. HTTP 402 Challenge Issuance Tests
# ---------------------------------------------------------------------------


def test_unauthenticated_tool_returns_http_402_with_stellar_headers(test_env) -> None:
    client, _, settings = test_env
    resp = client.post("/v1/tools/market-intel", json={"pair": "XLM/USDC"})
    assert resp.status_code == 402
    assert resp.headers["X-Stellar-Payment-Network"] == "testnet"
    assert resp.headers["X-Stellar-Destination"] == settings.provider_destination
    assert resp.headers["X-Stellar-Asset"] == "XLM"
    assert resp.headers["X-Stellar-Amount-Stroops"] == "1000000"
    assert resp.headers["X-Stellar-Memo-Nonce"].startswith("op402-")
    assert resp.headers["X-Soroban-Escrow"] == settings.soroban_escrow_contract

    body = resp.json()
    assert body["error"] == "payment_required"
    assert body["challenge"]["price_stroops"] == 1_000_000
    assert body["challenge"]["memo_nonce"] == resp.headers["X-Stellar-Memo-Nonce"]


def test_usdc_tool_402_includes_testnet_usdc_issuer(test_env) -> None:
    client, _, _ = test_env
    resp = client.post("/v1/tools/yield-oracle", json={"asset": "USDC", "amount_usd": 5000})
    assert resp.status_code == 402
    assert resp.headers["X-Stellar-Asset"] == "USDC"
    assert resp.headers["X-Stellar-Asset-Issuer"] == STELLAR_TESTNET_USDC_ISSUER
    assert resp.headers["X-Stellar-Amount-Stroops"] == "500000"


def test_public_health_and_mcp_catalog_do_not_require_payment(test_env) -> None:
    client, _, _ = test_env
    h = client.get("/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    m = client.get("/v1/mcp/tools")
    assert m.status_code == 200
    tool_ids = [t["id"] for t in m.json()["tools"]]
    assert set(tool_ids) == {"market-intel", "soroban-audit", "yield-oracle"}


# ---------------------------------------------------------------------------
# 3. Payment Verification & Horizon Response Validation Tests
# ---------------------------------------------------------------------------


def test_valid_xlm_payment_unlocks_tool_with_verifiable_receipt(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    chal_resp = client.post("/v1/tools/market-intel", json={"pair": "XLM/USDC"})
    nonce = chal_resp.headers["X-Stellar-Memo-Nonce"]

    tx_hash = make_tx_hash("valid-xlm-payment")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.1000000",
        asset_type="native",
    )
    sig = sign_agent_request(buyer_kp, tx_hash, nonce, "/v1/tools/market-intel")

    ok = client.post(
        "/v1/tools/market-intel",
        json={"pair": "XLM/USDC", "horizon_minutes": 30},
        headers={
            "X-Stellar-Tx-Hash": tx_hash,
            "X-Stellar-Memo-Nonce": nonce,
            "X-Agent-Public-Key": buyer_kp.public_key,
            "X-Agent-Signature": sig,
        },
    )
    assert ok.status_code == 200
    receipt = ok.json()
    assert receipt["tool"] == "market-intel"
    assert receipt["tx_hash"] == tx_hash
    assert receipt["payer"] == buyer_kp.public_key
    assert receipt["paid_stroops"] == 1_000_000
    assert len(receipt["task_hash"]) == 64
    assert len(receipt["output_hash"]) == 64
    assert f"testnet/tx/{tx_hash}" in receipt["explorer_url"]


def test_valid_usdc_payment_unlocks_yield_oracle(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    chal_resp = client.post("/v1/tools/yield-oracle")
    nonce = chal_resp.headers["X-Stellar-Memo-Nonce"]

    tx_hash = make_tx_hash("valid-usdc-payment")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.0500000",
        asset_type="credit_alphanum4",
        asset_code="USDC",
        asset_issuer=STELLAR_TESTNET_USDC_ISSUER,
    )
    ok = client.post(
        "/v1/tools/yield-oracle",
        json={"asset": "USDC", "amount_usd": 12000},
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert ok.status_code == 200
    assert ok.json()["asset"] == "USDC"
    assert ok.json()["paid_stroops"] == 500_000


def test_path_payment_strict_receive_accepted(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/yield-oracle").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("path-payment-usdc")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.0500000",
        asset_type="credit_alphanum4",
        asset_code="USDC",
        asset_issuer=STELLAR_TESTNET_USDC_ISSUER,
        op_type="path_payment_strict_receive",
    )
    resp = client.post(
        "/v1/tools/yield-oracle",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 200


def test_wrong_asset_rejected_for_usdc_tool(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/yield-oracle").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("wrong-asset-xlm-for-usdc")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="1.0000000",
        asset_type="native",
    )
    resp = client.post(
        "/v1/tools/yield-oracle",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 402
    assert resp.json()["code"] == "INSUFFICIENT_PAYMENT"


def test_underpayment_rejected(test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/soroban-audit").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("underpay")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.2499999",  # 1 stroop short of 0.25 XLM
        asset_type="native",
    )
    resp = client.post(
        "/v1/tools/soroban-audit",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 402
    assert resp.json()["code"] == "INSUFFICIENT_PAYMENT"


def test_wrong_destination_rejected(test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon) -> None:
    client, _, _ = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("wrong-dest")
    attacker_kp = Keypair.random()
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=attacker_kp.public_key,
        amount="0.1000000",
    )
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 402
    assert resp.json()["code"] == "INSUFFICIENT_PAYMENT"


def test_failed_onchain_transaction_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("failed-tx")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.1000000",
        successful=False,
    )
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "TX_FAILED"


def test_memo_mismatch_rejected(test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("wrong-memo")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo="op402-wrongmemo123456",
        destination=settings.provider_destination,
        amount="0.1000000",
    )
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "MEMO_MISMATCH"


def test_malformed_tx_hash_rejected(test_env) -> None:
    client, _, _ = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": "not-a-valid-hex-hash", "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == "INVALID_TX_HASH"


def test_horizon_missing_transaction_returns_402(test_env) -> None:
    client, _, _ = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": make_tx_hash("missing"), "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 402
    assert resp.json()["code"] == "TX_NOT_FOUND"


# ---------------------------------------------------------------------------
# 4. Replay Attack, Expiration & Signature Binding Tests
# ---------------------------------------------------------------------------


def test_replay_attack_same_tx_hash_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce1 = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    nonce2 = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("replay-tx")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce1,
        destination=settings.provider_destination,
        amount="0.1000000",
    )
    r1 = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce1},
    )
    assert r1.status_code == 200

    # Replay same tx_hash against second challenge
    r2 = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce2},
    )
    assert r2.status_code == 403
    assert r2.json()["code"] == "REPLAY_TX_HASH"


def test_replay_attack_same_nonce_with_different_tx_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx1 = make_tx_hash("nonce-replay-1")
    tx2 = make_tx_hash("nonce-replay-2")
    for tx in (tx1, tx2):
        fake_horizon.register_tx(
            tx_hash=tx,
            source_account=buyer_kp.public_key,
            memo=nonce,
            destination=settings.provider_destination,
            amount="0.1000000",
        )
    assert (
        client.post(
            "/v1/tools/market-intel",
            headers={"X-Stellar-Tx-Hash": tx1, "X-Stellar-Memo-Nonce": nonce},
        ).status_code
        == 200
    )
    r2 = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx2, "X-Stellar-Memo-Nonce": nonce},
    )
    assert r2.status_code == 403
    assert r2.json()["code"] == "REPLAY_NONCE"


def test_expired_challenge_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon, clock: ManualClock
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("expired-challenge")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.1000000",
    )
    clock.advance(121)
    resp = client.post(
        "/v1/tools/market-intel",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 402
    assert resp.json()["code"] == "CHALLENGE_EXPIRED"


def test_endpoint_cross_replay_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("cross-endpoint")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.2500000",
    )
    resp = client.post(
        "/v1/tools/soroban-audit",
        headers={"X-Stellar-Tx-Hash": tx_hash, "X-Stellar-Memo-Nonce": nonce},
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "ENDPOINT_MISMATCH"


def test_payer_signer_mismatch_rejected(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    client, _, settings = test_env
    other_kp = Keypair.random()
    nonce = client.post("/v1/tools/market-intel").headers["X-Stellar-Memo-Nonce"]
    tx_hash = make_tx_hash("signer-mismatch")
    fake_horizon.register_tx(
        tx_hash=tx_hash,
        source_account=buyer_kp.public_key,
        memo=nonce,
        destination=settings.provider_destination,
        amount="0.1000000",
    )
    # Signed by other_kp instead of buyer_kp
    sig = sign_agent_request(other_kp, tx_hash, nonce, "/v1/tools/market-intel")
    resp = client.post(
        "/v1/tools/market-intel",
        headers={
            "X-Stellar-Tx-Hash": tx_hash,
            "X-Stellar-Memo-Nonce": nonce,
            "X-Agent-Public-Key": other_kp.public_key,
            "X-Agent-Signature": sig,
        },
    )
    assert resp.status_code == 403
    assert resp.json()["code"] == "PAYER_SIGNER_MISMATCH"


# ---------------------------------------------------------------------------
# 5. Autonomous AgentBuyerClient & Budget Guardrail Tests
# ---------------------------------------------------------------------------


def test_agent_buyer_client_auto_negotiates_402_and_pays(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    test_client, _, _ = test_env
    counter = {"n": 0}

    def submit_payment(challenge: dict[str, Any]) -> str:
        counter["n"] += 1
        tx_hash = make_tx_hash(f"agent-auto-{counter['n']}")
        fake_horizon.register_tx(
            tx_hash=tx_hash,
            source_account=buyer_kp.public_key,
            memo=challenge["memo_nonce"],
            destination=challenge["destination"],
            amount=stroops_to_stellar_amount(challenge["price_stroops"]),
            asset_type="native" if challenge["asset"] == "XLM" else "credit_alphanum4",
            asset_code=None if challenge["asset"] == "XLM" else challenge["asset"],
            asset_issuer=challenge.get("asset_issuer"),
        )
        return tx_hash

    guardrail = BudgetGuardrail(max_per_task_stroops=3_000_000, max_session_stroops=5_000_000)
    buyer = AgentBuyerClient(
        keypair=buyer_kp,
        guardrail=guardrail,
        http_client=test_client,  # type: ignore[arg-type]
        payment_submitter=submit_payment,
    )

    receipt = buyer.call_tool("/v1/tools/soroban-audit", json_body={"contract_name": "orbit_escrow"})
    assert receipt["tool"] == "soroban-audit"
    assert receipt["payer"] == buyer_kp.public_key
    assert guardrail.spent_stroops == 2_500_000
    assert len(guardrail.payment_history) == 1


def test_agent_buyer_client_enforces_per_task_and_session_budget_caps(
    test_env, buyer_kp: Keypair, fake_horizon: FakeHorizon
) -> None:
    test_client, _, _ = test_env
    tx_idx = {"n": 0}

    def submit_payment(challenge: dict[str, Any]) -> str:
        tx_idx["n"] += 1
        tx_hash = make_tx_hash(f"budget-tx-{tx_idx['n']}")
        fake_horizon.register_tx(
            tx_hash=tx_hash,
            source_account=buyer_kp.public_key,
            memo=challenge["memo_nonce"],
            destination=challenge["destination"],
            amount=stroops_to_stellar_amount(challenge["price_stroops"]),
        )
        return tx_hash

    # Per-task cap of 1.5M stroops rejects 2.5M stroop soroban-audit
    guardrail = BudgetGuardrail(max_per_task_stroops=1_500_000, max_session_stroops=2_000_000)
    buyer = AgentBuyerClient(
        keypair=buyer_kp,
        guardrail=guardrail,
        http_client=test_client,  # type: ignore[arg-type]
        payment_submitter=submit_payment,
    )
    with pytest.raises(BudgetExceededError):
        buyer.call_tool("/v1/tools/soroban-audit")
    assert guardrail.spent_stroops == 0

    # Two 1.0M stroop market-intel calls succeed; the 3rd exceeds 2.0M session cap
    buyer.call_tool("/v1/tools/market-intel")
    buyer.call_tool("/v1/tools/market-intel")
    assert guardrail.spent_stroops == 2_000_000

    with pytest.raises(BudgetExceededError):
        buyer.call_tool("/v1/tools/market-intel")


def test_agent_buyer_client_rejects_disallowed_asset_or_network(
    test_env, buyer_kp: Keypair
) -> None:
    test_client, _, _ = test_env
    guardrail = BudgetGuardrail(allowed_assets=("XLM",), allowed_networks=("testnet",))
    buyer = AgentBuyerClient(
        keypair=buyer_kp,
        guardrail=guardrail,
        http_client=test_client,  # type: ignore[arg-type]
        payment_submitter=lambda _: make_tx_hash("never-called"),
    )
    # yield-oracle demands USDC -> rejected by asset policy
    with pytest.raises(PolicyViolationError):
        buyer.call_tool("/v1/tools/yield-oracle")

    # Network policy check
    strict_net = BudgetGuardrail(allowed_networks=("mainnet",))
    with pytest.raises(PolicyViolationError):
        strict_net.validate_and_reserve(
            network="testnet", asset="XLM", amount_stroops=100, endpoint="/v1/tools/market-intel"
        )
