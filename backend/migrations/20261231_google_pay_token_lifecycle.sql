-- GAIHP Google Pay Token Lifecycle Management persistence for the existing 1989SHACK database.
-- Private schema: these tables are not part of the Supabase Data API surface.
-- Stores token lifecycle metadata and notification hashes only; never card payloads or keys.
CREATE SCHEMA IF NOT EXISTS gaihp_private AUTHORIZATION postgres;
REVOKE ALL ON SCHEMA gaihp_private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA gaihp_private TO postgres, service_role;

CREATE TABLE IF NOT EXISTS gaihp_private.gaihp_google_pay_merchant_tokens (
    merchant_id TEXT NOT NULL CHECK (length(merchant_id) BETWEEN 1 AND 128),
    merchant_token_id TEXT NOT NULL CHECK (length(merchant_token_id) BETWEEN 1 AND 128),
    token_state TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (token_state IN ('ACTIVE', 'DISABLED')),
    is_in_use BOOLEAN NOT NULL DEFAULT TRUE,
    last_notification_timestamp TIMESTAMPTZ,
    last_message_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (merchant_id, merchant_token_id)
);

CREATE TABLE IF NOT EXISTS gaihp_private.gaihp_google_pay_notification_events (
    merchant_id TEXT NOT NULL CHECK (length(merchant_id) BETWEEN 1 AND 128),
    message_id TEXT NOT NULL CHECK (length(message_id) BETWEEN 1 AND 256),
    merchant_token_id TEXT NOT NULL CHECK (length(merchant_token_id) BETWEEN 1 AND 128),
    notification_timestamp TIMESTAMPTZ NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    response_status TEXT NOT NULL CHECK (response_status IN ('PROCESSING', 'SUCCESS', 'TOKEN_NOT_IN_USE', 'TOKEN_NOT_FOUND')),
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ,
    PRIMARY KEY (merchant_id, message_id)
);

CREATE INDEX IF NOT EXISTS idx_gaihp_google_pay_events_merchant_token_timestamp
    ON gaihp_private.gaihp_google_pay_notification_events
       (merchant_id, merchant_token_id, notification_timestamp DESC);

ALTER TABLE gaihp_private.gaihp_google_pay_merchant_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE gaihp_private.gaihp_google_pay_notification_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON TABLE
    gaihp_private.gaihp_google_pay_merchant_tokens,
    gaihp_private.gaihp_google_pay_notification_events
FROM PUBLIC, anon, authenticated;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
    gaihp_private.gaihp_google_pay_merchant_tokens,
    gaihp_private.gaihp_google_pay_notification_events
TO postgres, service_role;

COMMENT ON SCHEMA gaihp_private IS 'Private GAIHP backend persistence; not exposed through the Supabase Data API.';
COMMENT ON TABLE gaihp_private.gaihp_google_pay_merchant_tokens IS 'Merchant-scoped Google Pay token lifecycle state; seed only from a trusted token enrollment flow.';
COMMENT ON TABLE gaihp_private.gaihp_google_pay_notification_events IS 'Merchant-scoped idempotency/audit metadata for verified Google Pay notifications; no raw payloads.';
