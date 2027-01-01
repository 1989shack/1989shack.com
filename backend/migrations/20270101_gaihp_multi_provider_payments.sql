-- GAIHP multi-provider payment foundation.
-- Private schema only: no payment tables are exposed through the Supabase Data API.
CREATE SCHEMA IF NOT EXISTS gaihp_private AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA gaihp_private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA gaihp_private TO postgres, service_role;

CREATE TABLE IF NOT EXISTS gaihp_private.payment_merchants (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_firebase_uid TEXT NOT NULL CHECK (length(owner_firebase_uid) BETWEEN 1 AND 128),
  business_name TEXT NOT NULL CHECK (length(business_name) BETWEEN 2 AND 160),
  legal_name TEXT NOT NULL CHECK (length(legal_name) BETWEEN 2 AND 200),
  country_code CHAR(2) NOT NULL,
  default_currency CHAR(3) NOT NULL,
  website_url TEXT,
  status TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (status IN ('pending_review','approved','suspended','rejected')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_payment_merchants_owner_created
  ON gaihp_private.payment_merchants (owner_firebase_uid, created_at DESC);

CREATE TABLE IF NOT EXISTS gaihp_private.payment_api_keys (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  key_hash CHAR(64) NOT NULL UNIQUE,
  key_prefix TEXT NOT NULL,
  label TEXT NOT NULL DEFAULT 'Merchant API key',
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  revoked_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_payment_api_keys_merchant
  ON gaihp_private.payment_api_keys (merchant_id) WHERE revoked_at IS NULL;

CREATE TABLE IF NOT EXISTS gaihp_private.payment_provider_accounts (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  provider_code TEXT NOT NULL CHECK (provider_code IN ('mtn_momo','orange_money','stripe')),
  provider_merchant_reference TEXT,
  secret_ref TEXT,
  status TEXT NOT NULL DEFAULT 'pending_verification'
    CHECK (status IN ('pending_verification','active','suspended','rejected')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (merchant_id, provider_code, provider_merchant_reference)
);
CREATE INDEX IF NOT EXISTS idx_payment_provider_accounts_merchant
  ON gaihp_private.payment_provider_accounts (merchant_id, status);

CREATE TABLE IF NOT EXISTS gaihp_private.payment_transactions (
  id UUID PRIMARY KEY,
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  provider_account_id UUID REFERENCES gaihp_private.payment_provider_accounts(id),
  provider_code TEXT,
  provider_payment_reference TEXT,
  amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
  currency CHAR(3) NOT NULL,
  channel TEXT NOT NULL CHECK (channel IN ('gaihp_web','gaihp_android','gaihp_ios','woocommerce','shopify')),
  order_reference TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  return_url TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL CHECK (status IN ('requires_provider_setup','pending','requires_action','succeeded','failed','cancelled','partially_refunded','refunded')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (merchant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_payment_transactions_merchant_created
  ON gaihp_private.payment_transactions (merchant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_payment_transactions_provider_reference
  ON gaihp_private.payment_transactions (provider_code, provider_payment_reference)
  WHERE provider_payment_reference IS NOT NULL;

CREATE TABLE IF NOT EXISTS gaihp_private.payment_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  payment_id UUID NOT NULL REFERENCES gaihp_private.payment_transactions(id),
  event_type TEXT NOT NULL,
  from_status TEXT,
  to_status TEXT,
  event_data JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_payment_events_payment_created
  ON gaihp_private.payment_events (merchant_id, payment_id, created_at);

CREATE TABLE IF NOT EXISTS gaihp_private.payment_webhook_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  provider_code TEXT NOT NULL,
  provider_event_id TEXT NOT NULL,
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  payload_sha256 CHAR(64) NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  processed_at TIMESTAMPTZ,
  UNIQUE (provider_code, merchant_id, provider_event_id)
);

CREATE TABLE IF NOT EXISTS gaihp_private.payment_refunds (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  payment_id UUID NOT NULL REFERENCES gaihp_private.payment_transactions(id),
  amount_minor BIGINT NOT NULL CHECK (amount_minor > 0),
  currency CHAR(3) NOT NULL,
  reason TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  provider_refund_reference TEXT,
  status TEXT NOT NULL CHECK (status IN ('requested','pending','succeeded','failed','rejected')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  UNIQUE (merchant_id, idempotency_key)
);
CREATE INDEX IF NOT EXISTS idx_payment_refunds_payment
  ON gaihp_private.payment_refunds (merchant_id, payment_id, created_at);

CREATE TABLE IF NOT EXISTS gaihp_private.payment_reconciliation_runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  merchant_id UUID NOT NULL REFERENCES gaihp_private.payment_merchants(id),
  provider_code TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('queued','running','completed','failed','needs_review')),
  period_start TIMESTAMPTZ NOT NULL,
  period_end TIMESTAMPTZ NOT NULL,
  summary JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  completed_at TIMESTAMPTZ,
  CHECK (period_end > period_start)
);
CREATE TABLE IF NOT EXISTS gaihp_private.payment_reconciliation_items (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id UUID NOT NULL REFERENCES gaihp_private.payment_reconciliation_runs(id),
  payment_id UUID REFERENCES gaihp_private.payment_transactions(id),
  provider_reference TEXT,
  expected_amount_minor BIGINT,
  reported_amount_minor BIGINT,
  currency CHAR(3),
  result TEXT NOT NULL CHECK (result IN ('matched','missing_in_provider','missing_in_gaihp','amount_mismatch','currency_mismatch','needs_review')),
  details JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE gaihp_private.payment_merchants ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_api_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_provider_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_webhook_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_reconciliation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.payment_reconciliation_items ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON ALL TABLES IN SCHEMA gaihp_private FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA gaihp_private TO postgres, service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA gaihp_private TO postgres, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA gaihp_private
  REVOKE ALL ON TABLES FROM PUBLIC, anon, authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA gaihp_private
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO postgres, service_role;
ALTER DEFAULT PRIVILEGES IN SCHEMA gaihp_private
  GRANT USAGE, SELECT ON SEQUENCES TO postgres, service_role;

COMMENT ON SCHEMA gaihp_private IS 'Private GAIHP backend persistence; payment records are not exposed through the Supabase Data API.';
COMMENT ON TABLE gaihp_private.payment_api_keys IS 'Only SHA-256 API-key hashes are stored; plaintext keys are returned once at creation.';
