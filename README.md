# OrbitPay x402 — Autonomous AI-Agent HTTP 402 Payments & Soroban SLA Escrow

[![MIT License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Stellar Testnet](https://img.shields.io/badge/Stellar-Testnet%20Verified-10b981.svg)](deployments/testnet_proof.json)
[![Live Explorer](https://img.shields.io/badge/Live%20Explorer-GitHub%20Pages-38bdf8.svg)](https://manmohan63.github.io/stellar-orbitpay/)

> **Built from scratch in Dec 2026 for [Stellar Hacks: Full Orbit](https://dorahacks.io/hackathon/stellar-hacks-full-orbit/detail)**

**OrbitPay x402** is an end-to-end **Autonomous AI-Agent HTTP 402 Micropayment, SLA Milestone Escrow & Verifiable Tool-Marketplace Protocol** on **Stellar & Soroban**. It enables AI agents to discover MCP/API tools, autonomously negotiate `HTTP 402 Payment Required` challenges in XLM or USDC with strict budget guardrails, settle metered compute atomically via Soroban smart-contract escrows, and enforce trustless SLA deadline refunds.

- **Live Testnet Inspector & x402 Simulator**: https://manmohan63.github.io/stellar-orbitpay/
- **Agent Protocol & Coding Guide**: [`AGENTS.md`](AGENTS.md)
- **DoraHacks BUIDL Copy**: [`docs/DORAHACKS_BUIDL.md`](docs/DORAHACKS_BUIDL.md)
- **Machine-Readable On-Chain Proofs**: [`deployments/testnet_proof.json`](deployments/testnet_proof.json)

---

## Live Verified Stellar Testnet Proofs

All transactions below were executed live on **Stellar Testnet** (`Test SDF Network ; September 2015`) via [`scripts/run_testnet_transactions.py`](scripts/run_testnet_transactions.py) using ephemeral OS-temp keypairs (never committed to git) and are independently verifiable on **Stellar Expert** and **Horizon Testnet**:

### Agent Accounts (Friendbot-Funded on Stellar Testnet)

| Role | Public G-Address | Stellar Expert |
| :--- | :--- | :--- |
| **Client Buyer Agent** | `GD3KWL6YYSYMPYR34KQVJI4VGN2VQ4R2WJ57HT4E7BDI5GGSDFNLLW6B` | [View Account ↗](https://stellar.expert/explorer/testnet/account/GD3KWL6YYSYMPYR34KQVJI4VGN2VQ4R2WJ57HT4E7BDI5GGSDFNLLW6B) |
| **AI Tool Provider & Gateway** | `GAAZFIMQOEDUJRKR2SPLDTML3QWMZ3LQM3B247V2VT3OASM3HTNEFMIA` | [View Account ↗](https://stellar.expert/explorer/testnet/account/GAAZFIMQOEDUJRKR2SPLDTML3QWMZ3LQM3B247V2VT3OASM3HTNEFMIA) |
| **SLA Escrow Custodian** | `GBDJORAYRSKCNZEXS7ZNZCJY622MAMKYQECQKTWPBSA3WT5QCV5DJVSF` | [View Account ↗](https://stellar.expert/explorer/testnet/account/GBDJORAYRSKCNZEXS7ZNZCJY622MAMKYQECQKTWPBSA3WT5QCV5DJVSF) |

### On-Chain Testnet Transactions (Ledgers `#6385206` – `#6385210`)

| # | Protocol Step | Amount / Atomic Split | Memo Nonce | Ledger | Stellar Expert Verification |
| :-: | :--- | :--- | :--- | :-: | :--- |
| **1** | **HTTP 402 Micropayment** (Market Intel) | `0.1000000 XLM` | `op402-3ecdbc3d653c751b` | `6385206` | [cface5dce9...18f8ea ↗](https://stellar.expert/explorer/testnet/tx/cface5dce98c1152a426ebdc81b59631e1a89b04044a73aed9739793c618f8ea) |
| **2** | **Open SLA Escrow #1** + `ManageData` Task Hash & SLA | `2.0000000 XLM` locked | `escrow-open-001` | `6385207` | [80700d85ef...b5bf72 ↗](https://stellar.expert/explorer/testnet/tx/80700d85ef143eec5048df6524133675a69f2779c36e47e7b4133e52ebb5bf72) |
| **3** | **Atomic Metered Settlement** + Output Proof | `0.75 XLM` paid / `1.25 XLM` refunded | `escrow-settle-001` | `6385208` | [a09fba390b...f43a15 ↗](https://stellar.expert/explorer/testnet/tx/a09fba390b7fc2f4c009a9a6620b86a19da75abafcca43d61ff86ceeb7f43a15) |
| **4** | **Trustless SLA Expiry Slash** (Escrow #2) | `1.5000000 XLM` full refund | `escrow-slash-002` | `6385209` | [f4cdafbeb0...3e4f56 ↗](https://stellar.expert/explorer/testnet/tx/f4cdafbeb0736d96095b1b8e006a72acc7174c536e9b666c2c290786033e4f56) |
| **5** | **Autonomous `AgentBuyerClient` ↔ FastAPI x402 E2E** (Soroban Audit Tool) | `0.2500000 XLM` live-verified | `op402-0888476e62d681c1` | `6385210` | [3968286e59...813faf ↗](https://stellar.expert/explorer/testnet/tx/3968286e59307e39a9ef1765eaaa2cae7ea1c9cfb50b8b3dc67a3c3744813faf) |

---

## Architecture

```mermaid
sequenceDiagram
    autonumber
    participant Buyer as Autonomous AgentBuyerClient
    participant Gateway as FastAPI x402 Gateway (@require_stellar_x402)
    participant Stellar as Stellar Testnet (Horizon + Soroban)

    Buyer->>Gateway: POST /v1/tools/soroban-audit
    Gateway-->>Buyer: HTTP 402 Payment Required (X-Stellar-Memo-Nonce, Amount, Destination, Soroban Escrow)
    Note over Buyer: BudgetGuardrail verifies per-task cap, session cap, asset & network
    Buyer->>Stellar: Submit Payment / Path-Payment (MemoText = nonce) OR open_escrow()
    Stellar-->>Buyer: Ledger Confirmation (~5s finality, tx_hash)
    Buyer->>Gateway: Retry POST + X-Stellar-Tx-Hash + X-Agent-Public-Key + Ed25519 X-Agent-Signature
    Gateway->>Stellar: Verify tx.successful, memo, source_account, destination, asset & stroops
    Note over Gateway: Atomically mark tx_hash & memo_nonce consumed (replay protection)
    Gateway-->>Buyer: HTTP 200 OK + Tool Output + SHA-256 task_hash / output_hash Receipt
```

---

## Core Components

### 1. Soroban Rust Smart Contract (`contracts/orbit_escrow/`)
- Real `#![no_std]` `soroban-sdk` (`30.0.0`, Stellar Protocol 30) contract (`OrbitEscrowContract`):
  - `open_escrow(client, provider_agent, token, max_amount, sla_deadline, task_hash) -> u64` — pulls `max_amount` from `client` (`client.require_auth()`) into escrow custody.
  - `settle_with_proof(escrow_id, output_hash, metered_amount) -> SettlementReceipt` — requires `provider_agent.require_auth()`, enforces `now <= sla_deadline`, rejects replayed `output_hash` via `DataKey::UsedOutput(BytesN<32>)`, and atomically pays `metered_amount` to `provider_agent` while refunding `max_amount - metered_amount` to `client`.
  - `slash_expired(escrow_id) -> i128` — trustless full refund to `client` once `now > sla_deadline`.
- Includes 8 unit tests covering authorization enforcement, atomic metered splits, deadline slashing, cross-escrow output replay prevention, and boundary conditions. Compiled & tested automatically in [`.github/workflows/ci.yml`](.github/workflows/ci.yml).

### 2. HTTP 402 AI-Agent Gateway & Python SDK (`gateway/`)
- `@require_stellar_x402(price_stroops=..., asset="XLM"|"USDC")` FastAPI route decorator ([`gateway/app/x402.py`](gateway/app/x402.py))
- `HorizonPaymentVerifier` ([`gateway/app/verifier.py`](gateway/app/verifier.py)) with Ed25519 signature binding, path-payment support, challenge expiration, and atomic `tx_hash` + `memo_nonce` replay rejection.
- `AgentBuyerClient` & `BudgetGuardrail` ([`gateway/app/agent_client.py`](gateway/app/agent_client.py)) for zero-touch autonomous HTTP 402 negotiation with hard per-task and session caps.
- **27 passing `pytest` tests** in [`gateway/tests/test_x402_gateway.py`](gateway/tests/test_x402_gateway.py).

### 3. Live Stellar Testnet Inspector & Agent Marketplace (`explorer/`)
- Static-exported **Next.js 14 + TypeScript + Tailwind** web app deployed to GitHub Pages (`https://manmohan63.github.io/stellar-orbitpay/`):
  - **Live On-Chain Proof Inspector** fetching real transaction confirmations and XLM balances directly from `https://horizon-testnet.stellar.org`.
  - **Interactive HTTP 402 Handshake Simulator** with live guardrail sliders and replay-attack testing.
  - **Soroban Escrow State Machine Visualizer** demonstrating `open_escrow`, `settle_with_proof`, and `slash_expired`.

---

## Explorer Preview

![OrbitPay x402 Live Testnet Proof Inspector](docs/images/01-hero-testnet-proofs.png)
![OrbitPay x402 Interactive HTTP 402 Simulator & Soroban Escrow Visualizer](docs/images/02-x402-simulator-escrow.png)

---

## Quickstart

```bash
# 1. Clone repository
git clone https://github.com/Manmohan63/stellar-orbitpay.git
cd stellar-orbitpay

# 2. Run Gateway & 27 Pytest Tests
python -m venv .venv
source .venv/bin/activate  # Windows: .\.venv\Scripts\Activate.ps1
pip install -r gateway/requirements.txt
pytest gateway/tests -v

# 3. Start the x402 FastAPI Server
uvicorn gateway.app.main:app --reload --port 8000

# 4. Run Live Stellar Testnet Verification Script (ephemeral keys in OS temp dir)
python scripts/run_testnet_transactions.py

# 5. Run Soroban Rust Smart Contract Tests
cd contracts/orbit_escrow
cargo test -- --nocapture

# 6. Run Next.js Explorer Locally
cd ../../explorer
npm ci
npm run dev
```

---

## License

MIT License — see [`LICENSE`](LICENSE).
