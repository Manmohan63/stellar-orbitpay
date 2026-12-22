#![no_std]

use soroban_sdk::{
    contract, contracterror, contractevent, contractimpl, contracttype, token, Address, BytesN, Env,
};

const LEDGER_TTL_THRESHOLD: u32 = 17_280; // ~1 day at 5s ledger close
const LEDGER_TTL_BUMP: u32 = 518_400; // ~30 days at 5s ledger close

/// Structured error codes returned by the OrbitPay x402 Escrow Contract.
#[contracterror]
#[derive(Copy, Clone, Debug, Eq, PartialEq, PartialOrd, Ord)]
#[repr(u32)]
pub enum EscrowError {
    /// Budget or metered amount is invalid (e.g., max_amount <= 0 or metered_amount < 0).
    InvalidAmount = 1,
    /// SLA deadline must be strictly in the future when opening an escrow.
    InvalidDeadline = 2,
    /// Client agent and provider agent must be distinct Stellar addresses.
    SameParty = 3,
    /// Requested escrow ID does not exist in persistent storage.
    EscrowNotFound = 4,
    /// Escrow has already been settled or slashed and cannot transition again.
    EscrowNotActive = 5,
    /// Provider attempted to settle after the SLA deadline expired.
    DeadlinePassed = 6,
    /// Caller attempted to slash before the SLA deadline elapsed.
    DeadlineNotReached = 7,
    /// Provider metered fee exceeds the locked maximum escrow budget.
    MeteredExceedsMax = 8,
    /// Output proof hash was already consumed in a previous settlement (replay attempt).
    ReplayOutputHash = 9,
}

/// Lifecycle state of an autonomous agent task escrow.
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum EscrowStatus {
    Active,
    Settled,
    Slashed,
}

/// Persistent record for a single HTTP 402 / Soroban AI-agent SLA escrow.
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EscrowRecord {
    pub escrow_id: u64,
    pub client: Address,
    pub provider_agent: Address,
    pub token: Address,
    pub max_amount: i128,
    pub metered_amount: i128,
    pub refunded_amount: i128,
    pub sla_deadline: u64,
    pub created_at: u64,
    pub resolved_at: u64,
    pub task_hash: BytesN<32>,
    pub output_hash: BytesN<32>,
    pub status: EscrowStatus,
}

/// Receipt emitted and returned on atomic metered settlement.
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct SettlementReceipt {
    pub escrow_id: u64,
    pub provider_paid: i128,
    pub client_refunded: i128,
    pub output_hash: BytesN<32>,
    pub settled_at: u64,
}

/// Aggregate protocol telemetry stored in contract instance storage.
#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ProtocolStats {
    pub total_escrows: u64,
    pub settled_escrows: u64,
    pub slashed_escrows: u64,
    pub total_volume_locked: i128,
    pub total_provider_paid: i128,
    pub total_client_refunded: i128,
}

#[contracttype]
#[derive(Clone, Debug, Eq, PartialEq)]
pub enum DataKey {
    EscrowCount,
    Escrow(u64),
    UsedOutput(BytesN<32>),
    Stats,
}

#[contractevent]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EscrowOpened {
    #[topic]
    pub escrow_id: u64,
    pub client: Address,
    pub provider_agent: Address,
    pub token: Address,
    pub max_amount: i128,
    pub sla_deadline: u64,
    pub task_hash: BytesN<32>,
}

#[contractevent]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EscrowSettled {
    #[topic]
    pub escrow_id: u64,
    pub provider_agent: Address,
    pub client: Address,
    pub metered_amount: i128,
    pub refund_amount: i128,
    pub output_hash: BytesN<32>,
}

#[contractevent]
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct EscrowSlashed {
    #[topic]
    pub escrow_id: u64,
    pub client: Address,
    pub provider_agent: Address,
    pub refunded_amount: i128,
    pub slashed_at: u64,
}

#[contract]
pub struct OrbitEscrowContract;

#[contractimpl]
impl OrbitEscrowContract {
    /// Locks a maximum task budget (`max_amount`) of a Stellar Asset Contract token (XLM/USDC)
    /// from `client` into this escrow contract until `sla_deadline`, bound to `task_hash`.
    ///
    /// Returns the monotonically increasing `escrow_id`.
    pub fn open_escrow(
        env: Env,
        client: Address,
        provider_agent: Address,
        token: Address,
        max_amount: i128,
        sla_deadline: u64,
        task_hash: BytesN<32>,
    ) -> Result<u64, EscrowError> {
        client.require_auth();

        if max_amount <= 0 {
            return Err(EscrowError::InvalidAmount);
        }
        if client == provider_agent {
            return Err(EscrowError::SameParty);
        }

        let now = env.ledger().timestamp();
        if sla_deadline <= now {
            return Err(EscrowError::InvalidDeadline);
        }

        // Pull max_amount from client into escrow custody.
        let contract_addr = env.current_contract_address();
        let token_client = token::Client::new(&env, &token);
        token_client.transfer(&client, &contract_addr, &max_amount);

        let escrow_id: u64 = env
            .storage()
            .instance()
            .get(&DataKey::EscrowCount)
            .unwrap_or(0u64)
            .checked_add(1)
            .unwrap();

        let zero_hash = BytesN::from_array(&env, &[0u8; 32]);
        let record = EscrowRecord {
            escrow_id,
            client: client.clone(),
            provider_agent: provider_agent.clone(),
            token: token.clone(),
            max_amount,
            metered_amount: 0,
            refunded_amount: 0,
            sla_deadline,
            created_at: now,
            resolved_at: 0,
            task_hash: task_hash.clone(),
            output_hash: zero_hash,
            status: EscrowStatus::Active,
        };

        let escrow_key = DataKey::Escrow(escrow_id);
        env.storage().persistent().set(&escrow_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&escrow_key, LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        env.storage().instance().set(&DataKey::EscrowCount, &escrow_id);

        let mut stats = Self::load_stats(&env);
        stats.total_escrows += 1;
        stats.total_volume_locked += max_amount;
        env.storage().instance().set(&DataKey::Stats, &stats);
        env.storage()
            .instance()
            .extend_ttl(LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        EscrowOpened {
            escrow_id,
            client,
            provider_agent,
            token,
            max_amount,
            sla_deadline,
            task_hash,
        }
        .publish(&env);

        Ok(escrow_id)
    }

    /// Atomically settles an active escrow with a verifiable `output_hash` and `metered_amount`:
    /// - Pays `metered_amount` to `provider_agent`
    /// - Refunds `max_amount - metered_amount` back to `client`
    /// - Records `output_hash` in persistent replay-protection storage
    ///
    /// Requires authorization from `provider_agent` and must execute at or before `sla_deadline`.
    pub fn settle_with_proof(
        env: Env,
        escrow_id: u64,
        output_hash: BytesN<32>,
        metered_amount: i128,
    ) -> Result<SettlementReceipt, EscrowError> {
        let escrow_key = DataKey::Escrow(escrow_id);
        let mut record: EscrowRecord = env
            .storage()
            .persistent()
            .get(&escrow_key)
            .ok_or(EscrowError::EscrowNotFound)?;

        if record.status != EscrowStatus::Active {
            return Err(EscrowError::EscrowNotActive);
        }

        // Only the designated provider agent may submit the execution proof & metered usage.
        record.provider_agent.require_auth();

        let now = env.ledger().timestamp();
        if now > record.sla_deadline {
            return Err(EscrowError::DeadlinePassed);
        }

        if metered_amount < 0 {
            return Err(EscrowError::InvalidAmount);
        }
        if metered_amount > record.max_amount {
            return Err(EscrowError::MeteredExceedsMax);
        }

        // Prevent cross-escrow output proof replay.
        let output_key = DataKey::UsedOutput(output_hash.clone());
        if env.storage().persistent().has(&output_key) {
            return Err(EscrowError::ReplayOutputHash);
        }

        let refund_amount = record.max_amount - metered_amount;
        let contract_addr = env.current_contract_address();
        let token_client = token::Client::new(&env, &record.token);

        if metered_amount > 0 {
            token_client.transfer(&contract_addr, &record.provider_agent, &metered_amount);
        }
        if refund_amount > 0 {
            token_client.transfer(&contract_addr, &record.client, &refund_amount);
        }

        record.metered_amount = metered_amount;
        record.refunded_amount = refund_amount;
        record.output_hash = output_hash.clone();
        record.resolved_at = now;
        record.status = EscrowStatus::Settled;

        env.storage().persistent().set(&escrow_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&escrow_key, LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        env.storage().persistent().set(&output_key, &escrow_id);
        env.storage()
            .persistent()
            .extend_ttl(&output_key, LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.settled_escrows += 1;
        stats.total_provider_paid += metered_amount;
        stats.total_client_refunded += refund_amount;
        env.storage().instance().set(&DataKey::Stats, &stats);
        env.storage()
            .instance()
            .extend_ttl(LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        EscrowSettled {
            escrow_id,
            provider_agent: record.provider_agent,
            client: record.client,
            metered_amount,
            refund_amount,
            output_hash: output_hash.clone(),
        }
        .publish(&env);

        Ok(SettlementReceipt {
            escrow_id,
            provider_paid: metered_amount,
            client_refunded: refund_amount,
            output_hash,
            settled_at: now,
        })
    }

    /// Trustless SLA enforcement: anyone (client, keeper bot, or watcher agent) can trigger
    /// a full refund back to `client` once `sla_deadline` has strictly passed without settlement.
    pub fn slash_expired(env: Env, escrow_id: u64) -> Result<i128, EscrowError> {
        let escrow_key = DataKey::Escrow(escrow_id);
        let mut record: EscrowRecord = env
            .storage()
            .persistent()
            .get(&escrow_key)
            .ok_or(EscrowError::EscrowNotFound)?;

        if record.status != EscrowStatus::Active {
            return Err(EscrowError::EscrowNotActive);
        }

        let now = env.ledger().timestamp();
        if now <= record.sla_deadline {
            return Err(EscrowError::DeadlineNotReached);
        }

        let refund_amount = record.max_amount;
        let contract_addr = env.current_contract_address();
        let token_client = token::Client::new(&env, &record.token);
        token_client.transfer(&contract_addr, &record.client, &refund_amount);

        record.metered_amount = 0;
        record.refunded_amount = refund_amount;
        record.resolved_at = now;
        record.status = EscrowStatus::Slashed;

        env.storage().persistent().set(&escrow_key, &record);
        env.storage()
            .persistent()
            .extend_ttl(&escrow_key, LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        let mut stats = Self::load_stats(&env);
        stats.slashed_escrows += 1;
        stats.total_client_refunded += refund_amount;
        env.storage().instance().set(&DataKey::Stats, &stats);
        env.storage()
            .instance()
            .extend_ttl(LEDGER_TTL_THRESHOLD, LEDGER_TTL_BUMP);

        EscrowSlashed {
            escrow_id,
            client: record.client,
            provider_agent: record.provider_agent,
            refunded_amount: refund_amount,
            slashed_at: now,
        }
        .publish(&env);

        Ok(refund_amount)
    }

    /// Reads an escrow record by ID.
    pub fn get_escrow(env: Env, escrow_id: u64) -> Result<EscrowRecord, EscrowError> {
        env.storage()
            .persistent()
            .get(&DataKey::Escrow(escrow_id))
            .ok_or(EscrowError::EscrowNotFound)
    }

    /// Returns whether an execution `output_hash` has already been consumed.
    pub fn is_output_used(env: Env, output_hash: BytesN<32>) -> bool {
        env.storage()
            .persistent()
            .has(&DataKey::UsedOutput(output_hash))
    }

    /// Returns aggregate protocol metrics across all escrows.
    pub fn get_stats(env: Env) -> ProtocolStats {
        Self::load_stats(&env)
    }

    fn load_stats(env: &Env) -> ProtocolStats {
        env.storage()
            .instance()
            .get(&DataKey::Stats)
            .unwrap_or(ProtocolStats {
                total_escrows: 0,
                settled_escrows: 0,
                slashed_escrows: 0,
                total_volume_locked: 0,
                total_provider_paid: 0,
                total_client_refunded: 0,
            })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use soroban_sdk::testutils::{Address as _, Ledger as _};
    use soroban_sdk::Env;

    fn setup_fixture() -> (Env, Address, Address, Address, Address) {
        let env = Env::default();
        env.mock_all_auths();
        env.ledger().with_mut(|li| {
            li.timestamp = 1_700_000_000;
        });

        let token_admin = Address::generate(&env);
        let client_addr = Address::generate(&env);
        let provider_addr = Address::generate(&env);

        let sac = env.register_stellar_asset_contract_v2(token_admin);
        let token_id = sac.address();
        let token_admin_client = token::StellarAssetClient::new(&env, &token_id);
        token_admin_client.mint(&client_addr, &100_000_000); // 10 XLM in stroops

        let contract_id = env.register(OrbitEscrowContract, ());
        (env, client_addr, provider_addr, token_id, contract_id)
    }

    #[test]
    fn test_open_and_metered_atomic_settlement() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let token_client = token::Client::new(&env, &token_id);

        let task_hash = BytesN::from_array(&env, &[0x11; 32]);
        let output_hash = BytesN::from_array(&env, &[0x22; 32]);
        let deadline = 1_700_000_600; // +10 minutes

        let escrow_id = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &10_000_000, // 1.0 XLM max budget
            &deadline,
            &task_hash,
        );
        assert_eq!(escrow_id, 1);
        assert_eq!(token_client.balance(&client_addr), 90_000_000);
        assert_eq!(token_client.balance(&contract_id), 10_000_000);

        // Provider completes task using 3.5M stroops (0.35 XLM); 6.5M stroops refunded atomically.
        env.ledger().with_mut(|li| {
            li.timestamp = 1_700_000_120;
        });
        let receipt = contract.settle_with_proof(&escrow_id, &output_hash, &3_500_000);
        assert_eq!(receipt.escrow_id, 1);
        assert_eq!(receipt.provider_paid, 3_500_000);
        assert_eq!(receipt.client_refunded, 6_500_000);
        assert_eq!(receipt.output_hash, output_hash);

        assert_eq!(token_client.balance(&provider_addr), 3_500_000);
        assert_eq!(token_client.balance(&client_addr), 96_500_000);
        assert_eq!(token_client.balance(&contract_id), 0);

        let record = contract.get_escrow(&escrow_id);
        assert_eq!(record.status, EscrowStatus::Settled);
        assert_eq!(record.metered_amount, 3_500_000);
        assert_eq!(record.refunded_amount, 6_500_000);
        assert!(contract.is_output_used(&output_hash));

        let stats = contract.get_stats();
        assert_eq!(stats.total_escrows, 1);
        assert_eq!(stats.settled_escrows, 1);
        assert_eq!(stats.slashed_escrows, 0);
        assert_eq!(stats.total_provider_paid, 3_500_000);
        assert_eq!(stats.total_client_refunded, 6_500_000);
    }

    #[test]
    fn test_slash_expired_sla_deadline() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let token_client = token::Client::new(&env, &token_id);

        let task_hash = BytesN::from_array(&env, &[0x33; 32]);
        let deadline = 1_700_000_300;

        let escrow_id = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &25_000_000,
            &deadline,
            &task_hash,
        );

        // Attempt to slash at exact deadline must fail.
        env.ledger().with_mut(|li| {
            li.timestamp = deadline;
        });
        let early = contract.try_slash_expired(&escrow_id);
        assert_eq!(early, Err(Ok(EscrowError::DeadlineNotReached)));

        // Advance past deadline -> trustless full refund succeeds.
        env.ledger().with_mut(|li| {
            li.timestamp = deadline + 1;
        });
        let refunded = contract.slash_expired(&escrow_id);
        assert_eq!(refunded, 25_000_000);
        assert_eq!(token_client.balance(&client_addr), 100_000_000);
        assert_eq!(token_client.balance(&provider_addr), 0);
        assert_eq!(token_client.balance(&contract_id), 0);

        let record = contract.get_escrow(&escrow_id);
        assert_eq!(record.status, EscrowStatus::Slashed);

        // Re-slashing an already slashed escrow must fail.
        let second_slash = contract.try_slash_expired(&escrow_id);
        assert_eq!(second_slash, Err(Ok(EscrowError::EscrowNotActive)));
    }

    #[test]
    fn test_replay_prevention_on_output_hash_and_double_settle() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);

        let task_1 = BytesN::from_array(&env, &[0x41; 32]);
        let task_2 = BytesN::from_array(&env, &[0x42; 32]);
        let shared_output = BytesN::from_array(&env, &[0x99; 32]);
        let deadline = 1_700_000_900;

        let id_1 = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &5_000_000,
            &deadline,
            &task_1,
        );
        let id_2 = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &5_000_000,
            &deadline,
            &task_2,
        );

        contract.settle_with_proof(&id_1, &shared_output, &2_000_000);

        // Double-settling escrow #1 fails with EscrowNotActive.
        let fresh_output = BytesN::from_array(&env, &[0xAA; 32]);
        assert_eq!(
            contract.try_settle_with_proof(&id_1, &fresh_output, &1_000_000),
            Err(Ok(EscrowError::EscrowNotActive))
        );

        // Replaying the same output_hash on escrow #2 fails with ReplayOutputHash.
        assert_eq!(
            contract.try_settle_with_proof(&id_2, &shared_output, &2_000_000),
            Err(Ok(EscrowError::ReplayOutputHash))
        );
    }

    #[test]
    fn test_settle_after_deadline_and_overcharge_rejected() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);

        let task_hash = BytesN::from_array(&env, &[0x55; 32]);
        let output_hash = BytesN::from_array(&env, &[0x56; 32]);
        let deadline = 1_700_000_500;

        let escrow_id = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &4_000_000,
            &deadline,
            &task_hash,
        );

        // Overcharging above max_amount is rejected.
        assert_eq!(
            contract.try_settle_with_proof(&escrow_id, &output_hash, &4_000_001),
            Err(Ok(EscrowError::MeteredExceedsMax))
        );

        // Negative metered amount is rejected.
        assert_eq!(
            contract.try_settle_with_proof(&escrow_id, &output_hash, &-1),
            Err(Ok(EscrowError::InvalidAmount))
        );

        // Settling after SLA deadline is rejected.
        env.ledger().with_mut(|li| {
            li.timestamp = deadline + 10;
        });
        assert_eq!(
            contract.try_settle_with_proof(&escrow_id, &output_hash, &1_000_000),
            Err(Ok(EscrowError::DeadlinePassed))
        );
    }

    #[test]
    fn test_validation_guards_on_open_escrow() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let task_hash = BytesN::from_array(&env, &[0x77; 32]);

        // Zero or negative max_amount rejected.
        assert_eq!(
            contract.try_open_escrow(
                &client_addr,
                &provider_addr,
                &token_id,
                &0,
                &1_700_000_600,
                &task_hash
            ),
            Err(Ok(EscrowError::InvalidAmount))
        );

        // Same client and provider rejected.
        assert_eq!(
            contract.try_open_escrow(
                &client_addr,
                &client_addr,
                &token_id,
                &1_000_000,
                &1_700_000_600,
                &task_hash
            ),
            Err(Ok(EscrowError::SameParty))
        );

        // Past or current deadline rejected.
        assert_eq!(
            contract.try_open_escrow(
                &client_addr,
                &provider_addr,
                &token_id,
                &1_000_000,
                &1_700_000_000,
                &task_hash
            ),
            Err(Ok(EscrowError::InvalidDeadline))
        );
    }

    #[test]
    fn test_open_escrow_records_client_authorization() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let task_hash = BytesN::from_array(&env, &[0x88; 32]);

        contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &1_000_000,
            &1_700_000_600,
            &task_hash,
        );

        let auths = env.auths();
        assert_eq!(auths.len(), 1);
        assert_eq!(auths[0].0, client_addr);
    }

    #[test]
    fn test_full_budget_and_zero_metered_edge_cases() {
        let (env, client_addr, provider_addr, token_id, contract_id) = setup_fixture();
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let token_client = token::Client::new(&env, &token_id);

        let deadline = 1_700_000_600;
        let id_full = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &5_000_000,
            &deadline,
            &BytesN::from_array(&env, &[0xA1; 32]),
        );
        let receipt_full = contract.settle_with_proof(
            &id_full,
            &BytesN::from_array(&env, &[0xB1; 32]),
            &5_000_000,
        );
        assert_eq!(receipt_full.provider_paid, 5_000_000);
        assert_eq!(receipt_full.client_refunded, 0);

        let id_zero = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &3_000_000,
            &deadline,
            &BytesN::from_array(&env, &[0xA2; 32]),
        );
        let receipt_zero = contract.settle_with_proof(
            &id_zero,
            &BytesN::from_array(&env, &[0xB2; 32]),
            &0,
        );
        assert_eq!(receipt_zero.provider_paid, 0);
        assert_eq!(receipt_zero.client_refunded, 3_000_000);
        assert_eq!(token_client.balance(&provider_addr), 5_000_000);
        assert_eq!(token_client.balance(&client_addr), 95_000_000);
    }

    #[test]
    #[should_panic]
    fn test_unauthorized_open_panics_without_client_auth() {
        let env = Env::default();
        env.ledger().with_mut(|li| {
            li.timestamp = 1_700_000_000;
        });
        let token_admin = Address::generate(&env);
        let client_addr = Address::generate(&env);
        let provider_addr = Address::generate(&env);
        let sac = env.register_stellar_asset_contract_v2(token_admin);
        let token_id = sac.address();
        let contract_id = env.register(OrbitEscrowContract, ());

        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &1_000_000,
            &1_700_000_600,
            &BytesN::from_array(&env, &[0xC1; 32]),
        );
    }

    #[test]
    #[should_panic]
    fn test_unauthorized_settle_panics_without_provider_auth() {
        let env = Env::default();
        env.ledger().with_mut(|li| {
            li.timestamp = 1_700_000_000;
        });

        let token_admin = Address::generate(&env);
        let client_addr = Address::generate(&env);
        let provider_addr = Address::generate(&env);
        let sac = env.register_stellar_asset_contract_v2(token_admin);
        let token_id = sac.address();
        let contract_id = env.register(OrbitEscrowContract, ());

        // Mint & open with mocked auths first.
        env.mock_all_auths();
        token::StellarAssetClient::new(&env, &token_id).mint(&client_addr, &10_000_000);
        let contract = OrbitEscrowContractClient::new(&env, &contract_id);
        let escrow_id = contract.open_escrow(
            &client_addr,
            &provider_addr,
            &token_id,
            &5_000_000,
            &1_700_000_600,
            &BytesN::from_array(&env, &[0x12; 32]),
        );

        // Clear mocked auths so provider_agent.require_auth() must fail.
        env.set_auths(&[]);
        contract.settle_with_proof(
            &escrow_id,
            &BytesN::from_array(&env, &[0x34; 32]),
            &1_000_000,
        );
    }
}
