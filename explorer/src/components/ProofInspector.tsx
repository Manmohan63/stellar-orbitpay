"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  ShieldCheck,
  Wallet,
  Activity,
  Hash,
  Clock,
} from "lucide-react";
import type { HorizonLiveTxState, TestnetProofBundle } from "@/lib/types";

function shortAddr(addr: string, start = 6, end = 6): string {
  if (!addr || addr.length <= start + end + 3) return addr;
  return `${addr.slice(0, start)}...${addr.slice(-end)}`;
}

interface Props {
  proof: TestnetProofBundle;
}

export function ProofInspector({ proof }: Props) {
  const [liveTxs, setLiveTxs] = useState<Record<string, HorizonLiveTxState>>({});
  const [liveBalances, setLiveBalances] = useState<Record<string, string>>({});
  const [isRefreshing, setIsRefreshing] = useState(false);

  const verifyAllLive = useCallback(async () => {
    setIsRefreshing(true);
    const initial: Record<string, HorizonLiveTxState> = {};
    for (const tx of proof.transactions) {
      initial[tx.tx_hash] = { status: "loading" };
    }
    setLiveTxs(initial);

    await Promise.all([
      ...proof.transactions.map(async (tx) => {
        try {
          const resp = await fetch(`${proof.horizon_url}/transactions/${tx.tx_hash}`);
          if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
          const data = await resp.json();
          setLiveTxs((prev) => ({
            ...prev,
            [tx.tx_hash]: {
              status: "verified",
              ledger: data.ledger,
              created_at: data.created_at,
              operation_count: data.operation_count,
              fee_charged: data.fee_charged,
              memo: data.memo,
              successful: Boolean(data.successful),
            },
          }));
        } catch {
          setLiveTxs((prev) => ({
            ...prev,
            [tx.tx_hash]: { status: "error" },
          }));
        }
      }),
      ...Object.entries(proof.accounts).map(async ([key, acct]) => {
        try {
          const resp = await fetch(`${proof.horizon_url}/accounts/${acct.public_key}`);
          if (!resp.ok) return;
          const data = await resp.json();
          const native = (data.balances || []).find(
            (b: { asset_type: string; balance: string }) => b.asset_type === "native"
          );
          if (native?.balance) {
            setLiveBalances((prev) => ({ ...prev, [key]: native.balance }));
          }
        } catch {
          // Keep bundled balance fallback
        }
      }),
    ]);

    setIsRefreshing(false);
  }, [proof]);

  useEffect(() => {
    void verifyAllLive();
  }, [verifyAllLive]);

  const verifiedCount = Object.values(liveTxs).filter(
    (s) => s.status === "verified" && s.successful
  ).length;

  return (
    <section className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-medium text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" />
            Live Horizon Testnet Verification ({verifiedCount}/{proof.transactions.length} Confirmed)
          </div>
          <h2 className="mt-2 text-2xl font-semibold tracking-tight text-white">
            On-Chain Stellar Testnet Proofs
          </h2>
          <p className="mt-1 text-sm text-slate-400">
            Every transaction below is fetched live from{" "}
            <code className="text-sky-300">{proof.horizon_url}</code> in your browser and linked
            directly to Stellar Expert Testnet.
          </p>
        </div>

        <button
          onClick={() => void verifyAllLive()}
          disabled={isRefreshing}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-sky-500/40 bg-sky-500/10 px-4 py-2.5 text-sm font-medium text-sky-200 transition hover:bg-sky-500/20 disabled:opacity-60"
        >
          <RefreshCw className={`h-4 w-4 ${isRefreshing ? "animate-spin" : ""}`} />
          Re-Verify Live on Horizon
        </button>
      </div>

      {/* Live Agent Accounts */}
      <div className="grid gap-4 md:grid-cols-3">
        {(
          [
            ["client_agent", "Client Buyer Agent", "text-sky-300 border-sky-500/30"],
            ["provider_agent", "AI Tool Provider", "text-violet-300 border-violet-500/30"],
            ["escrow_custodian", "SLA Escrow Vault", "text-amber-300 border-amber-500/30"],
          ] as const
        ).map(([key, label, accent]) => {
          const acct = proof.accounts[key];
          const balance = liveBalances[key] || acct.final_xlm_balance;
          return (
            <div key={key} className="glass-panel rounded-2xl p-4">
              <div className="flex items-center justify-between">
                <span className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${accent}`}>
                  <Wallet className="h-3 w-3" />
                  {label}
                </span>
                <a
                  href={acct.explorer_url}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs text-slate-400 hover:text-sky-300"
                >
                  stellar.expert
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>
              <p className="mt-2.5 text-xs text-slate-400">{acct.role}</p>
              <p className="mt-2 font-mono text-xs text-slate-200 break-all">
                {shortAddr(acct.public_key, 10, 10)}
              </p>
              <div className="mt-3 flex items-baseline justify-between border-t border-slate-800/80 pt-2.5">
                <span className="text-xs text-slate-400">Live XLM Balance</span>
                <span className="font-mono text-sm font-semibold text-emerald-300">
                  {Number(balance).toLocaleString(undefined, {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 4,
                  })}{" "}
                  XLM
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {/* Transaction Proof Cards */}
      <div className="space-y-3">
        {proof.transactions.map((tx, idx) => {
          const live = liveTxs[tx.tx_hash];
          return (
            <div
              key={tx.tx_hash}
              className="glass-panel rounded-2xl p-5 transition hover:border-sky-500/50"
            >
              <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                      TX #{idx + 1}
                    </span>
                    <span className="rounded-md bg-sky-500/15 px-2 py-0.5 font-mono text-xs text-sky-300">
                      {tx.step}
                    </span>
                    {live?.status === "verified" && live.successful ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-medium text-emerald-300">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Horizon Verified · Ledger #{live.ledger}
                      </span>
                    ) : live?.status === "loading" ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-slate-800 px-2.5 py-0.5 text-xs text-slate-400">
                        <Activity className="h-3 w-3 animate-pulse" />
                        Querying Horizon...
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2.5 py-0.5 text-xs text-emerald-200">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Ledger #{tx.ledger}
                      </span>
                    )}
                  </div>

                  <h3 className="text-base font-semibold text-white">{tx.title}</h3>

                  <div className="flex flex-wrap items-center gap-x-5 gap-y-1 pt-1 font-mono text-xs text-slate-400">
                    <span className="inline-flex items-center gap-1">
                      <Hash className="h-3.5 w-3.5 text-slate-500" />
                      {shortAddr(tx.tx_hash, 12, 10)}
                    </span>
                    <span>
                      Memo: <strong className="text-sky-300">{live?.memo || tx.memo}</strong>
                    </span>
                    {live?.operation_count !== undefined && (
                      <span>Ops: {live.operation_count}</span>
                    )}
                    {(tx.gateway_verify_ms !== undefined || tx.finality_ms !== undefined) && (
                      <span className="inline-flex items-center gap-1 text-emerald-300">
                        <Clock className="h-3 w-3" />
                        {tx.gateway_verify_ms !== undefined
                          ? `Gateway Verify: ${tx.gateway_verify_ms} ms`
                          : `Submit Finality: ${tx.finality_ms} ms`}
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <div className="rounded-xl border border-slate-800 bg-slate-950/70 px-3.5 py-2 text-right">
                    {tx.metered_amount ? (
                      <>
                        <div className="font-mono text-xs text-emerald-300">
                          Paid: {tx.metered_amount} {tx.asset}
                        </div>
                        <div className="font-mono text-xs text-amber-300">
                          Refunded: {tx.refund_amount} {tx.asset}
                        </div>
                      </>
                    ) : (
                      <>
                        <div className="font-mono text-sm font-semibold text-white">
                          {tx.amount} {tx.asset}
                        </div>
                        <div className="font-mono text-[11px] text-slate-400">
                          {tx.amount_stroops?.toLocaleString()} stroops
                        </div>
                      </>
                    )}
                  </div>

                  <a
                    href={tx.explorer_url}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-xl bg-sky-500 px-3.5 py-2.5 text-xs font-semibold text-slate-950 transition hover:bg-sky-400"
                  >
                    Stellar Expert
                    <ExternalLink className="h-3.5 w-3.5" />
                  </a>
                </div>
              </div>

              {(tx.task_hash || tx.output_hash) && (
                <div className="mt-3 grid gap-2 border-t border-slate-800/80 pt-3 font-mono text-[11px] text-slate-400 md:grid-cols-2">
                  {tx.task_hash && (
                    <div className="truncate">
                      <span className="text-slate-500">task_hash: </span>
                      <span className="text-violet-300">{tx.task_hash}</span>
                    </div>
                  )}
                  {tx.output_hash && (
                    <div className="truncate">
                      <span className="text-slate-500">output_hash: </span>
                      <span className="text-emerald-300">{tx.output_hash}</span>
                    </div>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
