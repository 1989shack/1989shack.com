# GAIHP Payments for WooCommerce

A WooCommerce gateway scaffold that creates a payment intent through GAIHP. It is deliberately disabled by default and fails closed when GAIHP does not return an approved provider checkout URL.

## Installation

1. Connect the target WordPress site and audit its WooCommerce version, checkout type, HPOS setting, and existing gateway plugins.
2. Package this directory as a plugin ZIP and install it in WordPress.
3. In WooCommerce → Settings → Payments → GAIHP, enter the merchant UUID and one-time GAIHP API key.
4. Leave the gateway disabled until GAIHP has approved the merchant, verified the provider account, enabled a provider adapter, and completed sandbox tests.

## Current limitations

- Payment intent creation is implemented; provider checkout creation is not yet enabled by the GAIHP backend.
- The gateway therefore refuses checkout unless a future provider adapter returns a checkout URL.
- Refund execution is intentionally disabled. The gateway never reports a refund as completed.
- Asynchronous order completion from provider webhooks requires a verified GAIHP-to-WooCommerce notification relay and is not included in this scaffold.
- Classic WooCommerce checkout is the initial target. Checkout Blocks compatibility and HPOS compatibility testing are still required before production use.

Do not enable this gateway for live checkout until all listed limitations are resolved and the integration has passed end-to-end tests.
