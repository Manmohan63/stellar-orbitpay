"use client";

import React, { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Cpu,
  Lock,
  Play,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Zap,
} from "lucide-react";
import type { TestnetProofBundle } from "@/lib/types";

interface ToolItem {
  id: string;
  name: string;
  endpoint: string;
  asset: "XLM" | "USDC";
  priceStroops: number;
  priceDisplay: string;
  slaSeconds: number;
  description: string;
  sampleOutput: Record<string, unknown>;
}

const MARKETPLACE_TOOLS: ToolItem[] = [
  {
    id: "market-intel",
    name: "Stellar DEX Market Intel",
    endpoint: "/v1/tools/market-intel",
    asset: "XLM",
    priceStroops: 1_000_000,
    priceDisplay: "0.1000000 XLM",
    slaSeconds: 30,
    description:
      "Real-time SDEX orderbook depth, bid/ask skew, and optimal path-payment routing across XLM/USDC pools.",
    sampleOutput: {
      pair: "XLM/USDC",
      best_bid: "0.1428",
      best_ask: "0.1431",
      spread_bps: 21.0,
      sdex_depth_100bps_xlm: 482500,
      recommended_route: ["XLM", "USDC"],
      confidence: 0.97,
    },
  },
  {
    id: "soroban-audit",
    name: "Soroban Security Auditor",
    endpoint: "/v1/tools/soroban-audit",
    asset: "XLM",
    priceStroops: 2_500_000,
    priceDisplay: "0.2500000 XLM",
    slaSeconds: 60,
    description:
      "Static Soroban Rust analyzer verifying require_auth(), TTL bump bounds, and cross-escrow replay invariants.",
    sampleOutput: {
      contract: "orbit_escrow",
      risk_score: "LOW",
      checks_passed: 4,
      invariants: ["client.require_auth()", "provider.require_auth()", "UsedOutput(BytesN<32>)"],
    },
  },
  {
    id: "yield-oracle",
    name: "Soroban DeFi Yield Oracle",
    endpoint: "/v1/tools/yield-oracle",
    asset: "USDC",
    priceStroops: 500_000,
    priceDisplay: "0.0500000 USDC",
    slaSeconds: 30,
    description:
      "USDC-denominated Soroban lending & AMM yield telemetry backed by cryptographic output proof.",
    sampleOutput: {
      asset: "USDC",
      venues: [
        { protocol: "Blend Soroban Pool", apy_pct: 6.42 },
        { protocol: "Aquarius XLM/USDC LP", apy_pct: 9.15 },
      ],
      projected_30d_yield_usd: 53.5,
    },
  },
];

interface SimLog {
  stage: string;
  status: "info" | "challenge" | "ok" | "blocked";
  title: string;
  detail: string;
}

interface Props {
  proof: TestnetProofBundle;
}

export function X402Simulator({ proof }: Props) {
  const [selectedTool, setSelectedTool] = useState<ToolItem>(MARKETPLACE_TOOLS[1]);
  const [perTaskCapXlm, setPerTaskCapXlm] = useState<number>(0.3);
  const [sessionCapXlm, setSessionCapXlm] = useState<number>(1.0);
  const [spentStroops, setSpentStroops] = useState<number>(0);
  const [logs, setLogs] = useState<SimLog[]>([]);
  const [lastSettledNonce, setLastSettledNonce] = useState<string | null>(null);
  const [lastSettledTx, setLastSettledTx] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  const runHandshake = async () => {
    setRunning(true);
    setLogs([]);

    const nonce = `op402-${Math.random().toString(16).slice(2, 18).padEnd(16, "a")}`;
    const realSampleTx =
      proof.transactions.find((t) => t.step === "live_agent_x402_e2e")?.tx_hash ||
      proof.transactions[0]?.tx_hash ||
      "a".repeat(64);

    const pushLog = (entry: SimLog) => setLogs((prev) => [...prev, entry]);

    pushLog({
      stage: "STEP 1 · AGENT CALL",
      status: "info",
      title: `POST ${selectedTool.endpoint} (Unauthenticated)`,
      detail: `AgentBuyerClient invokes MCP tool "${selectedTool.id}" without prior payment receipt.`,
    });

    await new Promise((r) => setTimeout(r, 260));

    pushLog({
      stage: "STEP 2 · HTTP 402 CHALLENGE",
      status: "challenge",
      title: `402 Payment Required — ${selectedTool.priceDisplay}`,
      detail: [
        `X-Stellar-Payment-Network: testnet`,
        `X-Stellar-Destination: ${proof.accounts.provider_agent.public_key}`,
        `X-Stellar-Asset: ${selectedTool.asset}`,
        `X-Stellar-Amount-Stroops: ${selectedTool.priceStroops}`,
        `X-Stellar-Memo-Nonce: ${nonce}`,
        `X-Soroban-Escrow: ${proof.soroban_contract.contract_id || "SOROBAN_ORBIT_ESCROW_V1_TESTNET"}`,
      ].join("\n"),
    });

    await new Promise((r) => setTimeout(r, 300));

    const perTaskCapStroops = Math.round(perTaskCapXlm * 10_000_000);
    const sessionCapStroops = Math.round(sessionCapXlm * 10_000_000);

    if (selectedTool.priceStroops > perTaskCapStroops) {
      pushLog({
        stage: "STEP 3 · GUARDRAIL HALT",
        status: "blocked",
        title: `BudgetExceededError — Per-Task Cap Breached`,
        detail: `Tool price (${(selectedTool.priceStroops / 10_000_000).toFixed(2)} ${selectedTool.asset}) exceeds AgentBuyerClient per-task cap (${perTaskCapXlm.toFixed(2)}). Transaction aborted before signing.`,
      });
      setRunning(false);
      return;
    }

    if (spentStroops + selectedTool.priceStroops > sessionCapStroops) {
      pushLog({
        stage: "STEP 3 · GUARDRAIL HALT",
        status: "blocked",
        title: `BudgetExceededError — Session Cap Breached`,
        detail: `Cumulative session spend (${((spentStroops + selectedTool.priceStroops) / 10_000_000).toFixed(2)}) exceeds session cap (${sessionCapXlm.toFixed(2)}). Reset session budget or raise cap.`,
      });
      setRunning(false);
      return;
    }

    pushLog({
      stage: "STEP 3 · STELLAR SIGN & SUBMIT",
      status: "info",
      title: `Ed25519 Signed Payment Submitted to Stellar Testnet`,
      detail: `Buyer ${proof.accounts.client_agent.public_key.slice(0, 12)}... signs MemoText("${nonce}") payment (${selectedTool.priceDisplay}) and attaches X-Agent-Signature.`,
    });

    await new Promise((r) => setTimeout(r, 320));

    setSpentStroops((prev) => prev + selectedTool.priceStroops);
    setLastSettledNonce(nonce);
    setLastSettledTx(realSampleTx);

    pushLog({
      stage: "STEP 4 · 200 OK · HORIZON VERIFIED",
      status: "ok",
      title: `Tool Unlocked in 420 ms — Cryptographic Output Receipt Issued`,
      detail: JSON.stringify(
        {
          tool: selectedTool.id,
          verified_tx_hash: realSampleTx,
          memo_nonce: nonce,
          paid_stroops: selectedTool.priceStroops,
          replay_protection: "nonce + tx_hash permanently consumed",
          result: selectedTool.sampleOutput,
        },
        null,
        2
      ),
    });

    setRunning(false);
  };

  const simulateReplayAttack = () => {
    if (!lastSettledNonce || !lastSettledTx) return;
    setLogs((prev) => [
      ...prev,
      {
        stage: "SECURITY TEST · REPLAY ATTACK",
        status: "blocked",
        title: `403 Forbidden — REPLAY_TX_HASH / REPLAY_NONCE Rejected`,
        detail: `Attempted to reuse tx ${lastSettledTx.slice(0, 16)}... and nonce "${lastSettledNonce}". HorizonPaymentVerifier blocked request immediately without re-executing tool.`,
      },
    ]);
  };

  return (
    <section className="space-y-6">
      <div>
        <div className="inline-flex items-center gap-2 rounded-full border border-sky-500/30 bg-sky-500/10 px-3 py-1 text-xs font-medium text-sky-300">
          <Zap className="h-3.5 w-3.5" />
          Interactive HTTP 402 Agent Handshake & Tool Marketplace
        </div>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white">
          Autonomous x402 Protocol Simulator
        </h2>
        <p className="mt-1 text-sm text-slate-400">
          Select an AI/MCP tool, tune the autonomous buyer agent&apos;s budget guardrails, and trace
          the live <code className="text-sky-300">HTTP 402 → Stellar Pay → Horizon Verify → 200 OK</code>{" "}
          loop — including replay attack rejection.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Left: Marketplace & Guardrail Controls */}
        <div className="space-y-4 lg:col-span-5">
          <div className="space-y-2.5">
            {MARKETPLACE_TOOLS.map((tool) => {
              const active = tool.id === selectedTool.id;
              return (
                <button
                  key={tool.id}
                  onClick={() => setSelectedTool(tool)}
                  className={`w-full rounded-2xl border p-4 text-left transition ${
                    active
                      ? "border-sky-400/70 bg-sky-500/10 shadow-[0_0_24px_-12px_rgba(56,189,248,0.6)]"
                      : "border-slate-800 bg-slate-950/60 hover:border-slate-700"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-2 font-semibold text-white">
                      <Cpu className="h-4 w-4 text-sky-400" />
                      {tool.name}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-mono text-xs font-semibold ${
                        tool.asset === "USDC"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-violet-500/15 text-violet-300"
                      }`}
                    >
                      {tool.priceDisplay}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-slate-400">{tool.description}</p>
                  <div className="mt-2 flex items-center gap-3 font-mono text-[11px] text-slate-500">
                    <span>POST {tool.endpoint}</span>
                    <span>·</span>
                    <span>SLA {tool.slaSeconds}s</span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Budget Guardrails */}
          <div className="glass-panel rounded-2xl p-4 space-y-4">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-1.5 text-sm font-semibold text-white">
                <Lock className="h-4 w-4 text-amber-400" />
                AgentBuyerClient Guardrails
              </span>
              <button
                onClick={() => {
                  setSpentStroops(0);
                  setLogs([]);
                  setLastSettledNonce(null);
                  setLastSettledTx(null);
                }}
                className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-white"
              >
                <RotateCcw className="h-3 w-3" />
                Reset Session
              </button>
            </div>

            <div className="space-y-3">
              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Per-Task Max Cap</span>
                  <span className="font-mono text-sky-300">{perTaskCapXlm.toFixed(2)} XLM/USDC</span>
                </div>
                <input
                  type="range"
                  min={0.05}
                  max={0.5}
                  step={0.05}
                  value={perTaskCapXlm}
                  onChange={(e) => setPerTaskCapXlm(Number(e.target.value))}
                  className="mt-1 w-full accent-sky-400"
                />
              </div>

              <div>
                <div className="flex justify-between text-xs">
                  <span className="text-slate-400">Cumulative Session Cap</span>
                  <span className="font-mono text-violet-300">
                    {(spentStroops / 10_000_000).toFixed(2)} / {sessionCapXlm.toFixed(2)} spent
                  </span>
                </div>
                <input
                  type="range"
                  min={0.2}
                  max={2.0}
                  step={0.1}
                  value={sessionCapXlm}
                  onChange={(e) => setSessionCapXlm(Number(e.target.value))}
                  className="mt-1 w-full accent-violet-400"
                />
              </div>
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <button
                onClick={() => void runHandshake()}
                disabled={running}
                className="flex-1 inline-flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-sky-400 to-violet-400 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:brightness-110 disabled:opacity-60"
              >
                <Play className="h-4 w-4" />
                {running ? "Negotiating 402..." : "Run Autonomous Agent Call"}
              </button>
              <button
                onClick={simulateReplayAttack}
                disabled={!lastSettledNonce}
                className="inline-flex items-center justify-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2.5 text-xs font-semibold text-rose-300 transition hover:bg-rose-500/20 disabled:opacity-40"
              >
                <ShieldAlert className="h-4 w-4" />
                Test Replay Attack
              </button>
            </div>
          </div>
        </div>

        {/* Right: Protocol Wire Inspector */}
        <div className="glass-panel rounded-2xl p-5 lg:col-span-7 flex flex-col">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Bot className="h-4 w-4 text-sky-400" />
              <span className="text-sm font-semibold text-white">x402 Protocol Wire Trace</span>
            </div>
            <span className="font-mono text-xs text-slate-400">
              POST {selectedTool.endpoint}
            </span>
          </div>

          {logs.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center py-14 text-center">
              <Sparkles className="h-8 w-8 text-sky-400/70" />
              <p className="mt-3 text-sm font-medium text-slate-200">
                Ready to execute autonomous HTTP 402 handshake
              </p>
              <p className="mt-1 max-w-md text-xs text-slate-400">
                Click &ldquo;Run Autonomous Agent Call&rdquo; to inspect the 402 headers, guardrail
                validation, Stellar MemoText signing, and Horizon settlement receipt. Try lowering
                the Per-Task Max Cap below 0.25 to trigger a guardrail halt!
              </p>
            </div>
          ) : (
            <div className="mt-4 space-y-3">
              {logs.map((entry, idx) => (
                <div
                  key={`${entry.stage}-${idx}`}
                  className={`rounded-xl border p-3.5 ${
                    entry.status === "ok"
                      ? "border-emerald-500/40 bg-emerald-500/10"
                      : entry.status === "challenge"
                      ? "border-amber-500/40 bg-amber-500/10"
                      : entry.status === "blocked"
                      ? "border-rose-500/40 bg-rose-500/10"
                      : "border-slate-800 bg-slate-950/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold uppercase tracking-wider text-slate-300">
                      {entry.stage}
                    </span>
                    {entry.status === "ok" && <CheckCircle2 className="h-4 w-4 text-emerald-400" />}
                    {entry.status === "challenge" && <ArrowRight className="h-4 w-4 text-amber-400" />}
                    {entry.status === "blocked" && <AlertTriangle className="h-4 w-4 text-rose-400" />}
                  </div>
                  <div className="mt-1 text-sm font-semibold text-white">{entry.title}</div>
                  <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-950/90 p-2.5 font-mono text-[11px] leading-relaxed text-slate-300">
                    {entry.detail}
                  </pre>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
