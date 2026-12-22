# OrbitPay x402 — DoraHacks BUIDL Submission ("Stellar Hacks: Full Orbit")

## Project Name
**OrbitPay x402**

## One-Line Tagline
Autonomous AI-Agent HTTP 402 Micropayment Gateway, Soroban SLA Milestone Escrow & Verifiable Tool-Marketplace Protocol on Stellar.

## Links
- **GitHub Repository (Public, MIT)**: https://github.com/Manmohan63/stellar-orbitpay
- **Live Testnet Explorer & Interactive Simulator**: https://manmohan63.github.io/stellar-orbitpay/
- **Agent Specification (`AGENTS.md`)**: https://github.com/Manmohan63/stellar-orbitpay/blob/main/AGENTS.md
- **On-Chain Testnet Proof Manifest**: https://github.com/Manmohan63/stellar-orbitpay/blob/main/deployments/testnet_proof.json

---

## Vision & Problem Statement

Autonomous AI agents increasingly call external MCP servers, financial data oracles, static code auditors, and specialized inference endpoints. Today, integrating an agent with paid APIs still requires human-provisioned credit cards, monthly SaaS subscriptions, and static API keys — creating three structural failures:

1. **No Machine-Native Micropayments**: AI agents cannot pay `$0.01–$0.25` per tool call without human onboarding.
2. **Unbounded Wallet Risk**: Giving an LLM direct wallet access without deterministic per-task and session budget guardrails risks prompt-injected fund drains.
3. **No SLA Accountability for Variable-Cost Compute**: Paying upfront for an AI task offers zero recourse if the provider agent times out or uses only 35% of the quoted compute budget.

**OrbitPay x402** solves all three natively on **Stellar & Soroban**:
- **Sub-cent fees & ~5s finality** make true pay-per-call HTTP `402 Payment Required` viable in XLM and USDC (including Stellar path payments).
- **`AgentBuyerClient` + `BudgetGuardrail`** enforces hard per-task caps, cumulative session caps, and network/asset allowlists before a transaction is ever signed.
- **`OrbitEscrowContract` (Soroban Rust)** locks a maximum task budget against a `task_hash` and `sla_deadline`, atomically splitting actual metered fees to the provider and unused budget back to the client upon `output_hash` proof — or executing a trustless 100% refund via `slash_expired()` if the SLA deadline is missed.

---

## Architecture Overview

1. **Soroban Rust Smart Contract (`contracts/orbit_escrow/src/lib.rs`)**:
   - `#![no_std]` `soroban-sdk 30.0` (Stellar Protocol 30) contract implementing `open_escrow`, `settle_with_proof`, `slash_expired`, `get_escrow`, `is_output_used`, and `get_stats`.
   - Enforces strict `client.require_auth()` and `provider_agent.require_auth()`, persistent `UsedOutput(BytesN<32>)` replay protection, storage TTL extension, and structured `EscrowError` codes.
   - Verified with 8 Rust unit tests + `wasm32v1-none` release build in GitHub Actions CI.
2. **HTTP 402 FastAPI Gateway & Buyer SDK (`gateway/`)**:
   - `@require_stellar_x402(price_stroops=..., asset="XLM"|"USDC")` FastAPI decorator intercepting unauthenticated AI/MCP calls with standard `X-Stellar-*` and `X-Soroban-Escrow` headers.
   - `HorizonPaymentVerifier` verifying real Horizon Testnet transactions, memo nonces, path payments, Ed25519 agent signatures (`X-Agent-Signature`), and atomic replay protection.
   - `AgentBuyerClient` automating the full `402 → Guardrail Check → Stellar Sign & Pay → Ed25519 Retry → 200 OK` loop.
   - Covered by **27 passing `pytest` tests** (`gateway/tests/test_x402_gateway.py`).
3. **Live Stellar Testnet Inspector & Simulator (`explorer/`)**:
   - Next.js 14 + TypeScript + Tailwind static application deployed on GitHub Pages.
   - Queries `https://horizon-testnet.stellar.org` live in the browser to confirm ledger inclusion, memos, operation counts, and live account balances.
   - Includes an interactive HTTP 402 Handshake & Replay Attack Simulator plus a Soroban Escrow State Machine Visualizer.

---

## Verifiable Stellar Testnet On-Chain Proofs

Every address and transaction below is live on **Stellar Testnet** (`Test SDF Network ; September 2015`):

### Live Testnet Accounts
- **Client Buyer Agent**: [`GD3KWL6YYSYMPYR34KQVJI4VGN2VQ4R2WJ57HT4E7BDI5GGSDFNLLW6B`](https://stellar.expert/explorer/testnet/account/GD3KWL6YYSYMPYR34KQVJI4VGN2VQ4R2WJ57HT4E7BDI5GGSDFNLLW6B)
- **Provider Agent & Gateway Treasury**: [`GAAZFIMQOEDUJRKR2SPLDTML3QWMZ3LQM3B247V2VT3OASM3HTNEFMIA`](https://stellar.expert/explorer/testnet/account/GAAZFIMQOEDUJRKR2SPLDTML3QWMZ3LQM3B247V2VT3OASM3HTNEFMIA)
- **SLA Escrow Custodian**: [`GBDJORAYRSKCNZEXS7ZNZCJY622MAMKYQECQKTWPBSA3WT5QCV5DJVSF`](https://stellar.expert/explorer/testnet/account/GBDJORAYRSKCNZEXS7ZNZCJY622MAMKYQECQKTWPBSA3WT5QCV5DJVSF)

### Live Testnet Transactions
1. **HTTP 402 Micropayment (0.10 XLM, Memo `op402-3ecdbc3d653c751b`, Ledger `6385206`)**:
   https://stellar.expert/explorer/testnet/tx/cface5dce98c1152a426ebdc81b59631e1a89b04044a73aed9739793c618f8ea
2. **SLA Milestone Escrow #1 Open (2.00 XLM Locked + `ManageData` Task Hash & SLA, Ledger `6385207`)**:
   https://stellar.expert/explorer/testnet/tx/80700d85ef143eec5048df6524133675a69f2779c36e47e7b4133e52ebb5bf72
3. **Atomic Metered Settlement (0.75 XLM Provider + 1.25 XLM Client Refund + Output Proof, Ledger `6385208`)**:
   https://stellar.expert/explorer/testnet/tx/a09fba390b7fc2f4c009a9a6620b86a19da75abafcca43d61ff86ceeb7f43a15
4. **Trustless SLA Expiry Slash & Full Refund (1.50 XLM -> Client, Ledger `6385209`)**:
   https://stellar.expert/explorer/testnet/tx/f4cdafbeb0736d96095b1b8e006a72acc7174c536e9b666c2c290786033e4f56
5. **End-to-End Autonomous `AgentBuyerClient` ↔ FastAPI x402 Gateway (0.25 XLM Live Horizon Verified, Ledger `6385210`)**:
   https://stellar.expert/explorer/testnet/tx/3968286e59307e39a9ef1765eaaa2cae7ea1c9cfb50b8b3dc67a3c3744813faf

---

## How to Run Locally

```bash
git clone https://github.com/Manmohan63/stellar-orbitpay.git
cd stellar-orbitpay

# Gateway tests (27 passing)
python -m venv .venv && source .venv/bin/activate
pip install -r gateway/requirements.txt
pytest gateway/tests -v

# Execute fresh Stellar Testnet proof transactions
python scripts/run_testnet_transactions.py

# Soroban Rust smart contract tests & WASM release build
cd contracts/orbit_escrow
cargo test -- --nocapture
cargo build --target wasm32v1-none --release

# Next.js 14 Explorer UI
cd ../../explorer
npm ci && npm run dev
```

---

## Security & Freshness Guarantee
- 100% fresh code written in December 2026 under the MIT License.
- Zero Stellar secret keys (`S...`) exist anywhere in git history or tracked files (verified locally and enforced by CI `secret-scan` job).
- Full `AGENTS.md` included for both autonomous runtime AI agents and coding agents.
