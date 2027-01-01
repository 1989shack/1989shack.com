<?php
/**
 * Plugin Name: GAIHP Payments for WooCommerce
 * Description: Connects WooCommerce checkout to the GAIHP payment orchestration API.
 * Version: 0.1.0
 * Requires Plugins: woocommerce
 * Requires at least: 6.4
 * Requires PHP: 8.1
 * Author: 1989SHACK
 * License: Proprietary
 */

defined( 'ABSPATH' ) || exit;

add_action( 'plugins_loaded', 'gaihp_wc_init_gateway', 20 );

function gaihp_wc_init_gateway() {
    if ( ! class_exists( 'WC_Payment_Gateway' ) ) {
        return;
    }

    class WC_Gateway_GAIHP extends WC_Payment_Gateway {
        public function __construct() {
            $this->id                 = 'gaihp';
            $this->method_title       = __( 'GAIHP Payments', 'gaihp' );
            $this->method_description = __( 'Routes checkout through your approved GAIHP payment provider.', 'gaihp' );
            $this->has_fields         = false;
            $this->supports           = array( 'products', 'refunds' );
            $this->init_form_fields();
            $this->init_settings();
            $this->title        = $this->get_option( 'title', 'Mobile Money / Card (GAIHP)' );
            $this->description  = $this->get_option( 'description', '' );
            $this->enabled      = $this->get_option( 'enabled', 'no' );
            $this->api_url      = untrailingslashit( $this->get_option( 'api_url', 'https://one989shack-gaihp-api.onrender.com' ) );
            $this->merchant_id  = sanitize_text_field( $this->get_option( 'merchant_id', '' ) );
            $this->api_key      = $this->get_option( 'api_key', '' );
            add_action( 'woocommerce_update_options_payment_gateways_' . $this->id, array( $this, 'process_admin_options' ) );
        }

        public function init_form_fields() {
            $this->form_fields = array(
                'enabled' => array(
                    'title' => __( 'Enable/Disable', 'gaihp' ),
                    'type' => 'checkbox',
                    'label' => __( 'Enable GAIHP checkout (only after provider approval)', 'gaihp' ),
                    'default' => 'no',
                ),
                'title' => array(
                    'title' => __( 'Title', 'gaihp' ),
                    'type' => 'text',
                    'default' => 'Mobile Money / Card (GAIHP)',
                ),
                'description' => array(
                    'title' => __( 'Description', 'gaihp' ),
                    'type' => 'textarea',
                    'default' => __( 'Pay using a payment method offered by GAIHP.', 'gaihp' ),
                ),
                'api_url' => array(
                    'title' => __( 'GAIHP API URL', 'gaihp' ),
                    'type' => 'url',
                    'default' => 'https://one989shack-gaihp-api.onrender.com',
                ),
                'merchant_id' => array(
                    'title' => __( 'GAIHP Merchant ID', 'gaihp' ),
                    'type' => 'text',
                    'description' => __( 'The merchant UUID issued by GAIHP.', 'gaihp' ),
                ),
                'api_key' => array(
                    'title' => __( 'GAIHP Merchant API Key', 'gaihp' ),
                    'type' => 'password',
                    'description' => __( 'Server-side key issued by GAIHP. Never paste this into frontend code.', 'gaihp' ),
                ),
            );
        }

        public function payment_fields() {
            if ( $this->description ) {
                echo wp_kses_post( wpautop( $this->description ) );
            }
        }

        public function is_available() {
            return parent::is_available()
                && ! empty( $this->merchant_id )
                && ! empty( $this->api_key )
                && $this->enabled === 'yes';
        }

        public function process_payment( $order_id ) {
            $order = wc_get_order( $order_id );
            if ( ! $order ) {
                wc_add_notice( __( 'Unable to load this order. Please try again.', 'gaihp' ), 'error' );
                return false;
            }

            $currency = strtoupper( $order->get_currency() );
            $decimals = wc_get_price_decimals();
            $amount_minor = (int) round( (float) $order->get_total() * ( 10 ** $decimals ) );

            $payload = array(
                'merchant_id' => $this->merchant_id,
                'amount_minor' => $amount_minor,
                'currency' => $currency,
                'channel' => 'woocommerce',
                'order_reference' => (string) $order->get_id(),
                'idempotency_key' => 'wc-' . $order->get_id() . '-' . $order->get_order_key(),
                'return_url' => $this->get_return_url( $order ),
                'metadata' => array(
                    'woocommerce_order_id' => (string) $order->get_id(),
                    'site_url' => home_url(),
                ),
            );

            $response = wp_remote_post(
                $this->api_url . '/api/v1/payments',
                array(
                    'timeout' => 20,
                    'headers' => array(
                        'Content-Type' => 'application/json',
                        'Accept' => 'application/json',
                        'X-GAIHP-API-Key' => $this->api_key,
                    ),
                    'body' => wp_json_encode( $payload ),
                )
            );

            if ( is_wp_error( $response ) ) {
                wc_add_notice( __( 'GAIHP could not be reached. No payment was taken. Please try again.', 'gaihp' ), 'error' );
                return false;
            }

            $status_code = (int) wp_remote_retrieve_response_code( $response );
            $body = json_decode( wp_remote_retrieve_body( $response ), true );
            if ( $status_code < 200 || $status_code >= 300 || ! is_array( $body ) ) {
                wc_add_notice( __( 'GAIHP could not create a payment request. No payment was taken.', 'gaihp' ), 'error' );
                return false;
            }

            if ( empty( $body['checkout_url'] ) || empty( $body['id'] ) ) {
                $order->add_order_note( 'GAIHP intent ' . sanitize_text_field( (string) ( $body['id'] ?? 'unknown' ) ) . ' recorded without a provider checkout URL. Order remains unpaid.' );
                wc_add_notice( __( 'GAIHP is not yet enabled for live payments on this merchant account. Please choose another payment method.', 'gaihp' ), 'error' );
                return false;
            }

            $order->update_meta_data( '_gaihp_payment_id', sanitize_text_field( (string) $body['id'] ) );
            $order->save();

            return array(
                'result' => 'success',
                'redirect' => esc_url_raw( $body['checkout_url'] ),
            );
        }

        public function process_refund( $order_id, $amount = null, $reason = '' ) {
            $order = wc_get_order( $order_id );
            if ( ! $order || ! $order->get_meta( '_gaihp_payment_id' ) ) {
                return new WP_Error( 'gaihp_refund_unavailable', __( 'No GAIHP payment reference is available for this order.', 'gaihp' ) );
            }

            // Refund requests are not provider-executed until a live refund adapter is approved.
            return new WP_Error( 'gaihp_refund_not_enabled', __( 'GAIHP refunds are not enabled for this merchant yet. Do not mark this order refunded.', 'gaihp' ) );
        }
    }
}

add_filter( 'woocommerce_payment_gateways', 'gaihp_wc_register_gateway' );
function gaihp_wc_register_gateway( $gateways ) {
    $gateways[] = 'WC_Gateway_GAIHP';
    return $gateways;
}
