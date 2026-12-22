# AGENTS.md — OrbitPay x402 Agent Interaction & Engineering Guide

> **Stellar Hacks: Full Orbit** — Autonomous AI-Agent HTTP 402 Micropayments, SLA Milestone Escrows & Verifiable Tool Marketplace on Stellar & Soroban.

This document specifies how **both** (1) **autonomous runtime AI agents** (buyer agents & tool-provider seller agents) and (2) **AI coding agents** interact safely and deterministically with the `OrbitPay x402` protocol and repository.

---

## 1. Repository Map & Build/Test Commands

```text
stellar-orbitpay/
├── contracts/orbit_escrow/        # Soroban Rust #![no_std] SLA Escrow Smart Contract
│   ├── Cargo.toml
│   └── src/lib.rs                 # OrbitEscrowContract + unit tests
├── gateway/                       # Python 3.12 FastAPI HTTP 402 Gateway & Buyer SDK
│   ├── requirements.txt
│   ├── app/
│   │   ├── config.py              # Network, Horizon/Soroban URLs, stroop conversions
│   │   ├── crypto.py              # SHA-256 canonical hashing, MemoText nonce, Ed25519 signing
│   │   ├── verifier.py            # HorizonPaymentVerifier + replay & expiration guards
│   │   ├── x402.py                # @require_stellar_x402(...) FastAPI route decorator
│   │   ├── agent_client.py        # Autonomous AgentBuyerClient + BudgetGuardrail
│   │   └── main.py                # FastAPI server exposing MCP / AI tools
│   └── tests/test_x402_gateway.py # 24 pytest unit & integration tests
├── scripts/
│   └── run_testnet_transactions.py# Automated Stellar Testnet proof & verification runner
├── deployments/
│   └── testnet_proof.json         # Live verifiable Stellar Testnet addresses & tx hashes
├── explorer/                      # Next.js 14 + TypeScript + Tailwind static explorer
│   └── src/
│       ├── app/page.tsx           # Full-Orbit Dashboard
│       └── components/            # ProofInspector, X402Simulator, EscrowStateMachine
└── docs/
    ├── DORAHACKS_BUIDL.md         # Submission brief
    └── images/                    # Captured UI screenshots
```

### Verification Commands

```bash
# 1. Soroban Rust Smart Contract (requires rustc + wasm32-unknown-unknown target)
cd contracts/orbit_escrow
cargo test -- --nocapture
cargo build --target wasm32-unknown-unknown --release

# 2. FastAPI x402 Gateway & Buyer SDK
python -m venv .venv
source .venv/bin/activate   # Windows: .\.venv\Scripts\Activate.ps1
pip install -r gateway/requirements.txt
pytest gateway/tests -v

# 3. Live Stellar Testnet Transactions (uses ephemeral OS temp keypairs)
python scripts/run_testnet_transactions.py

# 4. Next.js 14 Static Explorer
cd explorer
npm ci
npm run build
```

---

## 2. Runtime Protocol for Autonomous Buyer & Seller AI Agents

### 2.1 Discovery (`GET /v1/mcp/tools`)
Buyer agents discover available paid AI/MCP tools, required asset (`XLM` or `USDC`), stroop prices, and SLA windows via:

```http
GET /v1/mcp/tools
```

### 2.2 HTTP 402 Payment Challenge Flow

1. **Initial Unauthenticated Tool Call**:
   ```http
   POST /v1/tools/soroban-audit HTTP/1.1
   Content-Type: application/json

   {"contract_name": "orbit_escrow", "focus": "auth-and-replay"}
   ```
2. **Gateway Intercept (`HTTP 402 Payment Required`)**:
   `@require_stellar_x402(price_stroops=2_500_000, asset="XLM")` responds with `402` and machine-readable headers:
   ```http
   HTTP/1.1 402 Payment Required
   X-Stellar-Payment-Network: testnet
   X-Stellar-Destination: G...
   X-Stellar-Asset: XLM
   X-Stellar-Amount-Stroops: 2500000
   X-Stellar-Amount: 0.2500000
   X-Stellar-Memo-Nonce: op402-a1b2c3d4e5f60708
   X-Soroban-Escrow: SOROBAN_ORBIT_ESCROW_V1_TESTNET
   X-OrbitPay-Challenge-Expires: 1766400300
   X-OrbitPay-Challenge-Hash: <sha256-hex>
   ```
3. **Buyer Agent Budget Guardrail Check**:
   Before signing any ledger transaction, `AgentBuyerClient` validates:
   - `network in guardrail.allowed_networks`
   - `asset in guardrail.allowed_assets`
   - `price_stroops <= guardrail.max_per_task_stroops`
   - `spent_stroops + price_stroops <= guardrail.max_session_stroops`
   Violations raise `BudgetExceededError` or `PolicyViolationError` immediately without touching the agent's signing key.
4. **Stellar Ledger Payment & Ed25519 Request Proof**:
   - Buyer submits a Stellar `payment` (or `path_payment_strict_receive` / `path_payment_strict_send`) to `X-Stellar-Destination` for `>= X-Stellar-Amount-Stroops` with `MemoText(X-Stellar-Memo-Nonce)` (strictly `<= 28` UTF-8 bytes).
   - Buyer signs the canonical binding string with its Ed25519 Stellar keypair:
     ```text
     orbitpay-x402:{tx_hash_lowercase}:{memo_nonce}:{endpoint_path}
     ```
   - Buyer retries the exact tool call with:
     ```http
     X-Stellar-Tx-Hash: <64-char-hex-tx-hash>
     X-Stellar-Memo-Nonce: op402-a1b2c3d4e5f60708
     X-Agent-Public-Key: G...
     X-Agent-Signature: <base64-ed25519-signature>
     ```
5. **Horizon Verification & Tool Unlock (`HTTP 200 OK`)**:
   - `HorizonPaymentVerifier` verifies signature, challenge expiry, endpoint match, `tx.successful == True`, `tx.memo == memo_nonce`, `tx.source_account == X-Agent-Public-Key`, destination, asset/issuer, and cumulative stroops `>= price_stroops`.
   - Both `tx_hash` and `memo_nonce` are atomically marked consumed (preventing replay attacks).
   - Tool executes and returns a `ToolExecutionReceipt` with canonical `task_hash`, `output_hash`, and `stellar.expert` URL.

### 2.3 Autonomous Buyer Python Usage

```python
from stellar_sdk import Keypair
from gateway.app.agent_client import AgentBuyerClient, BudgetGuardrail

# Load buyer secret from secure env / KMS (NEVER hardcode in source)
buyer_kp = Keypair.from_secret(os.environ["AGENT_BUYER_SECRET"])

client = AgentBuyerClient(
    keypair=buyer_kp,
    guardrail=BudgetGuardrail(
        max_per_task_stroops=3_000_000,   # 0.30 XLM max per single tool call
        max_session_stroops=15_000_000,   # 1.50 XLM max per agent session
        allowed_assets=("XLM", "USDC"),
        allowed_networks=("testnet",),
    ),
)

receipt = client.call_tool(
    "http://localhost:8000/v1/tools/soroban-audit",
    json_body={"contract_name": "orbit_escrow", "focus": "auth-and-replay"},
)
print(receipt["output_hash"], receipt["explorer_url"])
```

### 2.4 Error Codes for Retry & Recovery Logic

| HTTP Status | Error Code | Meaning / Agent Action |
| :--- | :--- | :--- |
| `402` | `payment_required` | Standard x402 challenge; verify guardrails, pay, and retry. |
| `402` | `CHALLENGE_EXPIRED` | Nonce TTL elapsed; request a fresh 402 challenge. |
| `402` | `TX_NOT_FOUND` | Horizon propagation lag; wait 500ms and retry same proof. |
| `402` | `INSUFFICIENT_PAYMENT` | Wrong destination, wrong asset/issuer, or underpaid stroops. |
| `403` | `REPLAY_TX_HASH` / `REPLAY_NONCE` | Do NOT retry with old proof; initiate a fresh 402 flow. |
| `403` | `INVALID_AGENT_SIGNATURE` / `PAYER_SIGNER_MISMATCH` | Ed25519 signature must match `tx.source_account`. |
| `403` | `ENDPOINT_MISMATCH` | Nonce is strictly bound to its original endpoint path. |

---

## 3. Soroban `OrbitEscrowContract` Lifecycle (Multi-Step SLA Tasks)

For long-running or variable-compute AI tasks, buyer & provider agents use `contracts/orbit_escrow/src/lib.rs`:

1. **`open_escrow(client, provider_agent, token, max_amount, sla_deadline, task_hash) -> escrow_id`**
   - Requires `client.require_auth()`. Pulls `max_amount` into escrow custody.
2. **`settle_with_proof(escrow_id, output_hash, metered_amount) -> SettlementReceipt`**
   - Requires `provider_agent.require_auth()` and `now <= sla_deadline`.
   - Enforces `0 <= metered_amount <= max_amount` and rejects any previously used `output_hash` (`EscrowError::ReplayOutputHash`).
   - Atomically pays `metered_amount` to `provider_agent` and refunds `max_amount - metered_amount` to `client`.
3. **`slash_expired(escrow_id) -> i128`**
   - Permissionless once `now > sla_deadline`: atomically refunds 100% of `max_amount` to `client` and transitions state to `EscrowStatus::Slashed`.

---

## 4. Non-Negotiable Security Invariants for Coding Agents

1. **Zero Secret Keys in Git**: NEVER write, log, or commit Stellar secret keys matching `S[A-Z2-7]{55}` anywhere in tracked files, fixtures, docs, or JSON proofs. Generate ephemeral Testnet keys strictly in the OS temp directory (`tempfile.mkdtemp`) and delete them after execution.
2. **Strict Authorization**: Every state-mutating Soroban entrypoint must retain `require_auth()` checks (`client` on `open_escrow`, `provider_agent` on `settle_with_proof`).
3. **Replay Protection**: Never remove `DataKey::UsedOutput(BytesN<32>)` in Soroban or `_consumed_tx_hashes` / `_consumed_nonces` in `HorizonPaymentVerifier`.
4. **TTL Hygiene**: Always extend persistent and instance storage TTLs after writes in Soroban contracts.
5. **Test Coverage**: Any change to `gateway/app/` must keep `pytest gateway/tests -v` passing (24+ tests), and any change to `contracts/orbit_escrow/` must pass `cargo test` and `wasm32-unknown-unknown` release build in CI.
