from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from stellar_sdk import Asset, Keypair, Network, Server, TransactionBuilder

from .config import STELLAR_TESTNET_USDC_ISSUER, stroops_to_stellar_amount
from .crypto import sign_agent_request
from .models import AssetCode


class BudgetExceededError(Exception):
    """Raised when an HTTP 402 price violates the autonomous buyer agent's spending guardrails."""


class PolicyViolationError(Exception):
    """Raised when a 402 challenge violates network or asset policy."""


@dataclass
class BudgetGuardrail:
    max_per_task_stroops: int = 5_000_000  # 0.5 XLM / USDC default per call
    max_session_stroops: int = 25_000_000  # 2.5 XLM / USDC default session cap
    allowed_assets: tuple[AssetCode, ...] = ("XLM", "USDC")
    allowed_networks: tuple[str, ...] = ("testnet",)
    spent_stroops: int = 0
    payment_history: list[dict[str, Any]] = field(default_factory=list)

    def validate_and_reserve(
        self,
        *,
        network: str,
        asset: str,
        amount_stroops: int,
        endpoint: str,
    ) -> None:
        if network not in self.allowed_networks:
            raise PolicyViolationError(
                f"Challenge network '{network}' not in allowed networks {self.allowed_networks}"
            )
        if asset not in self.allowed_assets:
            raise PolicyViolationError(
                f"Challenge asset '{asset}' not in allowed assets {self.allowed_assets}"
            )
        if amount_stroops <= 0:
            raise BudgetExceededError("Challenge amount must be positive")
        if amount_stroops > self.max_per_task_stroops:
            raise BudgetExceededError(
                f"Task price {amount_stroops} stroops exceeds per-task cap "
                f"{self.max_per_task_stroops} stroops for {endpoint}"
            )
        if self.spent_stroops + amount_stroops > self.max_session_stroops:
            raise BudgetExceededError(
                f"Session spend {self.spent_stroops + amount_stroops} stroops would exceed "
                f"session cap {self.max_session_stroops} stroops"
            )
        self.spent_stroops += amount_stroops


PaymentSubmitter = Callable[[dict[str, Any]], str]


class AgentBuyerClient:
    """
    Autonomous AI-Agent client that negotiates OrbitPay HTTP 402 challenges,
    enforces budget guardrails, signs & submits Stellar payments, and retries seamlessly.
    """

    def __init__(
        self,
        *,
        keypair: Keypair,
        guardrail: BudgetGuardrail | None = None,
        horizon_url: str = "https://horizon-testnet.stellar.org",
        network_passphrase: str = Network.TESTNET_NETWORK_PASSPHRASE,
        http_client: httpx.Client | None = None,
        payment_submitter: PaymentSubmitter | None = None,
    ) -> None:
        self.keypair = keypair
        self.guardrail = guardrail or BudgetGuardrail()
        self.horizon_url = horizon_url
        self.network_passphrase = network_passphrase
        self._http = http_client or httpx.Client(timeout=20.0)
        self._owns_http = http_client is None
        self._payment_submitter = payment_submitter or self._submit_stellar_payment

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def _submit_stellar_payment(self, challenge: dict[str, Any]) -> str:
        """Build, sign, and submit a real Stellar Testnet payment transaction with MemoText nonce."""
        server = Server(horizon_url=self.horizon_url)
        source_account = server.load_account(self.keypair.public_key)

        asset_code = challenge["asset"]
        if asset_code == "XLM":
            asset = Asset.native()
        else:
            issuer = challenge.get("asset_issuer") or STELLAR_TESTNET_USDC_ISSUER
            asset = Asset(asset_code, issuer)

        amount_str = stroops_to_stellar_amount(int(challenge["price_stroops"]))
        tx = (
            TransactionBuilder(
                source_account=source_account,
                network_passphrase=self.network_passphrase,
                base_fee=server.fetch_base_fee(),
            )
            .add_text_memo(str(challenge["memo_nonce"]))
            .append_payment_op(
                destination=str(challenge["destination"]),
                amount=amount_str,
                asset=asset,
            )
            .set_timeout(60)
            .build()
        )
        tx.sign(self.keypair)
        response = server.submit_transaction(tx)
        return str(response["hash"])

    def call_tool(
        self,
        url: str,
        *,
        method: str = "POST",
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Invoke a potentially HTTP-402-gated AI/MCP tool and settle payment automatically."""
        first_resp = self._http.request(method, url, json=json_body, params=params)
        if first_resp.status_code != 402:
            first_resp.raise_for_status()
            return first_resp.json()

        # Parse challenge from headers + body
        headers = first_resp.headers
        body = first_resp.json()
        challenge_body = body.get("challenge", {})

        network = headers.get("X-Stellar-Payment-Network") or challenge_body.get("network", "")
        destination = headers.get("X-Stellar-Destination") or challenge_body.get("destination", "")
        asset = headers.get("X-Stellar-Asset") or challenge_body.get("asset", "XLM")
        asset_issuer = headers.get("X-Stellar-Asset-Issuer") or challenge_body.get("asset_issuer")
        memo_nonce = headers.get("X-Stellar-Memo-Nonce") or challenge_body.get("memo_nonce", "")
        price_stroops = int(
            headers.get("X-Stellar-Amount-Stroops") or challenge_body.get("price_stroops", 0)
        )
        endpoint = challenge_body.get("endpoint") or httpx.URL(url).path

        self.guardrail.validate_and_reserve(
            network=network,
            asset=asset,
            amount_stroops=price_stroops,
            endpoint=endpoint,
        )

        challenge_dict = {
            "network": network,
            "destination": destination,
            "asset": asset,
            "asset_issuer": asset_issuer,
            "memo_nonce": memo_nonce,
            "price_stroops": price_stroops,
            "endpoint": endpoint,
        }

        tx_hash = self._payment_submitter(challenge_dict)
        signature = sign_agent_request(
            keypair=self.keypair,
            tx_hash=tx_hash.lower(),
            memo_nonce=memo_nonce,
            endpoint=endpoint,
        )

        retry_headers = {
            "X-Stellar-Tx-Hash": tx_hash,
            "X-Stellar-Memo-Nonce": memo_nonce,
            "X-Agent-Public-Key": self.keypair.public_key,
            "X-Agent-Signature": signature,
        }
        second_resp = self._http.request(
            method,
            url,
            json=json_body,
            params=params,
            headers=retry_headers,
        )
        second_resp.raise_for_status()

        self.guardrail.payment_history.append(
            {
                "endpoint": endpoint,
                "tx_hash": tx_hash,
                "memo_nonce": memo_nonce,
                "asset": asset,
                "amount_stroops": price_stroops,
                "destination": destination,
            }
        )
        return second_resp.json()
