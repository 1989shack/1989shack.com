-- GAIHP Google Pay Token Lifecycle Management persistence.
-- Apply only to the isolated staging database after reviewing its connection target.
-- This migration intentionally stores token metadata and notification hashes only;
-- it never stores encrypted/decrypted payment payloads or card credentials.

CREATE TABLE IF NOT EXISTS gaihp_google_pay_merchant_tokens (
    merchant_token_id TEXT PRIMARY KEY,
    token_state TEXT NOT NULL DEFAULT 'ACTIVE'
        CHECK (token_state IN ('ACTIVE', 'DISABLED')),
    is_in_use BOOLEAN NOT NULL DEFAULT TRUE,
    is_in_use BOOLEAN NOT NULL DEFAULT TRUE,
    last_notification_timestamp TIMESTAMPTZ,
    last_message_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS gaihp_google_pay_notification_events (
    message_id TEXT PRIMARY KEY,
    merchant_token_id TEXT NOT NULL,
    notification_timestamp TIMESTAMPTZ NOT NULL,
    payload_sha256 CHAR(64) NOT NULL,
    response_status TEXT NOT NULL
        CHECK (response_status IN (
            'PROCESSING', 'SUCCESS', 'TOKEN_NOT_IN_USE', 'TOKEN_NOT_FOUND'
        )),
    received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    processed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_gaihp_google_pay_events_token_timestamp
    ON gaihp_google_pay_notification_events
       (merchant_token_id, notification_timestamp DESC);

COMMENT ON TABLE gaihp_google_pay_merchant_tokens IS
    'Merchant-owned Google Pay token lifecycle state; seed from the trusted token enrollment flow.';
COMMENT ON TABLE gaihp_google_pay_notification_events IS
    'Idempotency/audit metadata for verified Google Pay lifecycle notifications; no raw payloads.';
