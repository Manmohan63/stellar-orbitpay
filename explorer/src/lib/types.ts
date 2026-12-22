export interface TestnetAccountProof {
  role: string;
  public_key: string;
  explorer_url: string;
  friendbot_funding_tx: string;
  final_xlm_balance: string;
}

export interface TestnetTxProof {
  step: string;
  title: string;
  tx_hash: string;
  ledger: number | null;
  memo: string;
  from: string;
  to?: string;
  to_provider?: string;
  to_client_refund?: string;
  asset: string;
  amount?: string;
  amount_stroops?: number;
  metered_amount?: string;
  refund_amount?: string;
  metered_stroops?: number;
  refund_stroops?: number;
  task_hash?: string;
  output_hash?: string;
  sla_deadline?: number;
  finality_ms?: number;
  gateway_verify_ms?: number;
  e2e_finality_ms?: number;
  successful: boolean;
  created_at?: string;
  explorer_url: string;
  horizon_url: string;
}

export interface SorobanContractInfo {
  contract_name: string;
  source_path: string;
  source_sha256: string;
  deployment_status: string;
  contract_id: string | null;
  soroban_rpc_url: string;
  explorer_url?: string;
  notes?: string;
}

export interface TestnetProofBundle {
  protocol: string;
  version: string;
  network: string;
  network_passphrase: string;
  horizon_url: string;
  soroban_rpc_url: string;
  generated_at: string;
  soroban_contract: SorobanContractInfo;
  accounts: {
    client_agent: TestnetAccountProof;
    provider_agent: TestnetAccountProof;
    escrow_custodian: TestnetAccountProof;
  };
  transactions: TestnetTxProof[];
}

export interface HorizonLiveTxState {
  status: "loading" | "verified" | "error";
  ledger?: number;
  created_at?: string;
  operation_count?: number;
  fee_charged?: string;
  memo?: string;
  successful?: boolean;
}
