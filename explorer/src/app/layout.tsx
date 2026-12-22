import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "OrbitPay x402 — Autonomous AI-Agent Payments & Soroban SLA Escrow",
  description:
    "Live Stellar Testnet Inspector, HTTP 402 AI-Agent Handshake Simulator, and Soroban SLA Milestone Escrow Visualizer for Stellar Hacks: Full Orbit.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#050814] text-slate-100 antialiased selection:bg-sky-500/30 selection:text-sky-200">
        {children}
      </body>
    </html>
  );
}
