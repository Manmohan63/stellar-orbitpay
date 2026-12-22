"use client";

import React, { useEffect, useState } from "react";
import {
  Activity,
  ExternalLink,
  Github,
  Orbit,
  ShieldCheck,
  Terminal,
  Zap,
} from "lucide-react";
import rawProof from "@/data/testnet_proof.json";
import type { TestnetProofBundle } from "@/lib/types";
import { ProofInspector } from "@/components/ProofInspector";
import { X402Simulator } from "@/components/X402Simulator";
import { EscrowStateMachine } from "@/components/EscrowStateMachine";

const proof = rawProof as unknown as TestnetProofBundle;

export default function HomePage() {
  const [latestLedger, setLatestLedger] = useState<number | null>(null);
  const [protocolVersion, setProtocolVersion] = useState<number | null>(null);

  useEffect(() => {
    fetch(proof.horizon_url)
      .then((r) => r.json())
      .then((data) => {
        if (data.history_latest_ledger) setLatestLedger(data.history_latest_ledger);
        if (data.current_protocol_version) setProtocolVersion(data.current_protocol_version);
      })
      .catch(() => {});
  }, []);

  return (
    <div className="min-h-screen">
      {/* Top Bar */}
      <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#050814]/85 backdrop-blur-md">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-4 py-3.5 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sky-400 to-violet-500 text-slate-950 shadow-lg shadow-sky-500/20">
              <Orbit className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-bold tracking-tight text-white">
                  OrbitPay x402
                </span>
                <span className="rounded-full border border-sky-500/30 bg-sky-500/10 px-2 py-0.5 font-mono text-[10px] font-semibold uppercase text-sky-300">
                  Stellar Testnet
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Autonomous AI-Agent HTTP 402 &amp; Soroban SLA Escrow
              </p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="hidden items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1.5 text-xs text-emerald-300 md:flex">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              <Activity className="h-3.5 w-3.5" />
              {latestLedger ? (
                <span className="font-mono">
                  Horizon Ledger #{latestLedger.toLocaleString()}
                  {protocolVersion ? ` · v${protocolVersion}` : ""}
                </span>
              ) : (
                <span>Stellar Testnet Live</span>
              )}
            </div>

            <a
              href="https://github.com/Manmohan63/stellar-orbitpay"
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900/80 px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-sky-500/50 hover:text-white"
            >
              <Github className="h-4 w-4" />
              GitHub Repo
              <ExternalLink className="h-3 w-3 opacity-60" />
            </a>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="mx-auto max-w-6xl space-y-14 px-4 py-10 sm:px-6">
        {/* Hero */}
        <section className="glass-panel relative overflow-hidden rounded-3xl p-7 sm:p-10">
          <div className="relative z-10 max-w-3xl space-y-4">
            <div className="inline-flex items-center gap-2 rounded-full border border-violet-400/30 bg-violet-500/10 px-3 py-1 text-xs font-medium text-violet-200">
              <ShieldCheck className="h-3.5 w-3.5" />
              Stellar Hacks: Full Orbit · Autonomous Agent Payment Infrastructure
            </div>
            <h1 className="text-3xl font-bold tracking-tight text-white sm:text-4xl lg:text-5xl">
              Machine-to-Machine{" "}
              <span className="bg-gradient-to-r from-sky-300 via-violet-300 to-emerald-300 bg-clip-text text-transparent">
                HTTP 402 Micropayments
              </span>{" "}
              &amp; Soroban SLA Escrows
            </h1>
            <p className="text-sm leading-relaxed text-slate-300 sm:text-base">
              OrbitPay x402 lets AI agents pay per API/MCP tool call in XLM or USDC with sub-second
              Horizon verification, cryptographic replay protection, strict buyer budget guardrails,
              and trustless Soroban smart-contract SLA milestone escrows.
            </p>

            <div className="grid gap-3 pt-3 sm:grid-cols-3">
              <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4">
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Zap className="h-4 w-4 text-sky-400" />
                  Live Testnet Proofs
                </div>
                <div className="mt-1.5 font-mono text-2xl font-bold text-white">
                  {proof.transactions.length} On-Chain Txs
                </div>
                <div className="text-xs text-emerald-300">Verified on Horizon Testnet</div>
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4">
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <ShieldCheck className="h-4 w-4 text-violet-400" />
                  Soroban Contract
                </div>
                <div className="mt-1.5 font-mono text-2xl font-bold text-white">
                  OrbitEscrow
                </div>
                <div className="text-xs text-violet-300">Metered Split + SLA Slash</div>
              </div>

              <div className="rounded-2xl border border-slate-800 bg-slate-950/70 p-4">
                <div className="flex items-center gap-2 text-xs text-slate-400">
                  <Terminal className="h-4 w-4 text-emerald-400" />
                  Gateway Verification
                </div>
                <div className="mt-1.5 font-mono text-2xl font-bold text-white">
                  &lt; 1.5s Finality
                </div>
                <div className="text-xs text-sky-300">Ed25519 + Memo Nonce Guard</div>
              </div>
            </div>
          </div>
        </section>

        {/* Live On-Chain Stellar Testnet Proofs */}
        <ProofInspector proof={proof} />

        {/* Interactive HTTP 402 Simulator */}
        <X402Simulator proof={proof} />

        {/* Soroban Escrow State Machine */}
        <EscrowStateMachine proof={proof} />
      </main>

      {/* Footer */}
      <footer className="mt-16 border-t border-slate-800/80 py-8">
        <div className="mx-auto flex max-w-6xl flex-col items-center justify-between gap-3 px-4 text-xs text-slate-500 sm:flex-row sm:px-6">
          <span>
            OrbitPay x402 · Built fresh Dec 2026 for Stellar Hacks: Full Orbit (MIT License)
          </span>
          <div className="flex items-center gap-4">
            <a
              href="https://github.com/Manmohan63/stellar-orbitpay"
              target="_blank"
              rel="noreferrer"
              className="hover:text-sky-300"
            >
              Source Code
            </a>
            <a
              href={proof.accounts.provider_agent.explorer_url}
              target="_blank"
              rel="noreferrer"
              className="hover:text-sky-300"
            >
              Provider on Stellar Expert
            </a>
            <a
              href={proof.horizon_url}
              target="_blank"
              rel="noreferrer"
              className="hover:text-sky-300"
            >
              Horizon Testnet
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
