"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  Clock,
  Code2,
  ExternalLink,
  Flame,
  Lock,
  RotateCcw,
  Shield,
  Split,
} from "lucide-react";
import type { TestnetProofBundle } from "@/lib/types";

type EscrowPhase = "Idle" | "Active" | "Settled" | "Slashed";

interface Props {
  proof: TestnetProofBundle;
}

export function EscrowStateMachine({ proof }: Props) {
  const [phase, setPhase] = useState<EscrowPhase>("Active");
  const [maxBudgetXlm, setMaxBudgetXlm] = useState<number>(2.0);
  const [meteredXlm, setMeteredXlm] = useState<number>(0.75);

  const clampedMetered = Math.min(meteredXlm, maxBudgetXlm);
  const refundXlm = Math.max(0, Number((maxBudgetXlm - clampedMetered).toFixed(4)));

  const openTx = proof.transactions.find((t) => t.step === "escrow_open");
  const settleTx = proof.transactions.find((t) => t.step === "escrow_metered_settle");
  const slashTx = proof.transactions.find((t) => t.step === "escrow_sla_slash");

  return (
    <section className="space-y-6">
      <div>
        <div className="inline-flex items-center gap-2 rounded-full border border-violet-500/30 bg-violet-500/10 px-3 py-1 text-xs font-medium text-violet-300">
          <Code2 className="h-3.5 w-3.5" />
          Soroban Rust Smart Contract (`contracts/orbit_escrow/src/lib.rs`)
        </div>
        <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white">
          OrbitEscrowContract State Machine Visualizer
        </h2>
        <p className="mt-1 text-sm text-slate-400">
          Inspect how <code className="text-violet-300">OrbitEscrowContract</code> enforces atomic
          metered splits, output-proof replay prevention, and trustless SLA deadline slashing.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* State Graph & Interactive Controls */}
        <div className="glass-panel rounded-2xl p-6 lg:col-span-7 space-y-6">
          {/* State Pills */}
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(
              [
                ["Idle", "Pre-Lock", Lock],
                ["Active", "Locked Vault", Shield],
                ["Settled", "Metered Split", Split],
                ["Slashed", "SLA Refund", Flame],
              ] as const
            ).map(([stateName, caption, Icon]) => {
              const isCurrent = phase === stateName;
              const style =
                stateName === "Settled" && isCurrent
                  ? "border-emerald-400 bg-emerald-500/15 text-emerald-200"
                  : stateName === "Slashed" && isCurrent
                  ? "border-rose-400 bg-rose-500/15 text-rose-200"
                  : stateName === "Active" && isCurrent
                  ? "border-sky-400 bg-sky-500/15 text-sky-200"
                  : isCurrent
                  ? "border-slate-400 bg-slate-800 text-white"
                  : "border-slate-800 bg-slate-950/60 text-slate-500";
              return (
                <div key={stateName} className={`rounded-xl border p-3 text-center transition ${style}`}>
                  <Icon className="mx-auto h-4 w-4" />
                  <div className="mt-1.5 text-sm font-semibold">{stateName}</div>
                  <div className="text-[11px] opacity-80">{caption}</div>
                </div>
              );
            })}
          </div>

          {/* Sliders */}
          <div className="grid gap-4 sm:grid-cols-2 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-400">Locked `max_amount`</span>
                <span className="font-mono text-sky-300">{maxBudgetXlm.toFixed(2)} XLM</span>
              </div>
              <input
                type="range"
                min={0.5}
                max={5.0}
                step={0.25}
                value={maxBudgetXlm}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  setMaxBudgetXlm(val);
                  if (meteredXlm > val) setMeteredXlm(val);
                }}
                className="mt-2 w-full accent-sky-400"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs">
                <span className="text-slate-400">Actual `metered_amount`</span>
                <span className="font-mono text-emerald-300">{clampedMetered.toFixed(2)} XLM</span>
              </div>
              <input
                type="range"
                min={0}
                max={maxBudgetXlm}
                step={0.05}
                value={clampedMetered}
                onChange={(e) => setMeteredXlm(Number(e.target.value))}
                className="mt-2 w-full accent-emerald-400"
              />
            </div>
          </div>

          {/* Atomic Fund Flow Preview */}
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <div className="text-xs text-slate-400">Escrow Contract Vault</div>
              <div className="mt-1 font-mono text-lg font-semibold text-white">
                {phase === "Active" ? `${maxBudgetXlm.toFixed(2)} XLM` : "0.00 XLM"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-500">
                {phase === "Active" ? "Held until proof or SLA expiry" : "Atomically drained"}
              </div>
            </div>

            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3.5">
              <div className="text-xs text-emerald-300">Provider Agent Payout</div>
              <div className="mt-1 font-mono text-lg font-semibold text-emerald-300">
                {phase === "Settled" ? `${clampedMetered.toFixed(2)} XLM` : "0.00 XLM"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                {phase === "Settled" ? "Metered compute settled" : "Paid only on valid proof"}
              </div>
            </div>

            <div className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3.5">
              <div className="text-xs text-amber-300">Client Agent Refund</div>
              <div className="mt-1 font-mono text-lg font-semibold text-amber-300">
                {phase === "Settled"
                  ? `${refundXlm.toFixed(2)} XLM`
                  : phase === "Slashed"
                  ? `${maxBudgetXlm.toFixed(2)} XLM`
                  : "0.00 XLM"}
              </div>
              <div className="mt-0.5 text-[11px] text-slate-400">
                {phase === "Slashed"
                  ? "100% trustless SLA slash refund"
                  : "Unused budget returned atomically"}
              </div>
            </div>
          </div>

          {/* Transition Action Buttons */}
          <div className="flex flex-wrap gap-2.5">
            <button
              onClick={() => setPhase("Active")}
              className="inline-flex items-center gap-1.5 rounded-xl border border-sky-500/40 bg-sky-500/15 px-3.5 py-2 text-xs font-semibold text-sky-200 transition hover:bg-sky-500/25"
            >
              <Lock className="h-3.5 w-3.5" />
              1. open_escrow()
            </button>
            <button
              onClick={() => setPhase("Settled")}
              className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25"
            >
              <CheckCircle2 className="h-3.5 w-3.5" />
              2a. settle_with_proof()
            </button>
            <button
              onClick={() => setPhase("Slashed")}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/25"
            >
              <Clock className="h-3.5 w-3.5" />
              2b. slash_expired()
            </button>
            <button
              onClick={() => setPhase("Idle")}
              className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
          </div>
        </div>

        {/* Right: Contract ABI & Real Testnet Links */}
        <div className="glass-panel rounded-2xl p-6 lg:col-span-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-white">Soroban Contract Interface</h3>
            <span className="rounded-md bg-violet-500/15 px-2 py-0.5 font-mono text-[11px] text-violet-300">
              #![no_std] · soroban-sdk 30
            </span>
          </div>

          <pre className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/90 p-3.5 font-mono text-[11px] leading-relaxed text-slate-300">
{`pub fn open_escrow(
  env: Env,
  client: Address,
  provider_agent: Address,
  token: Address,
  max_amount: i128,
  sla_deadline: u64,
  task_hash: BytesN<32>,
) -> Result<u64, EscrowError>

pub fn settle_with_proof(
  env: Env,
  escrow_id: u64,
  output_hash: BytesN<32>,
  metered_amount: i128,
) -> Result<SettlementReceipt, EscrowError>

pub fn slash_expired(
  env: Env,
  escrow_id: u64,
) -> Result<i128, EscrowError>`}
          </pre>

          <div className="space-y-2 border-t border-slate-800 pt-3">
            <div className="text-xs font-semibold text-slate-300">
              Live Testnet Executions of Each Transition
            </div>
            {[
              { label: "open_escrow (2.00 XLM lock)", tx: openTx },
              { label: "settle_with_proof (0.75 / 1.25 split)", tx: settleTx },
              { label: "slash_expired (1.50 XLM refund)", tx: slashTx },
            ].map(
              ({ label, tx }) =>
                tx && (
                  <a
                    key={tx.tx_hash}
                    href={tx.explorer_url}
                    target="_blank"
                    rel="noreferrer"
                    className="flex items-center justify-between rounded-xl border border-slate-800 bg-slate-950/60 px-3 py-2 text-xs text-slate-300 transition hover:border-sky-500/40 hover:text-sky-200"
                  >
                    <span>{label}</span>
                    <span className="inline-flex items-center gap-1 font-mono text-sky-400">
                      {tx.tx_hash.slice(0, 10)}...
                      <ExternalLink className="h-3 w-3" />
                    </span>
                  </a>
                )
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
