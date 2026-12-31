package com.shack.gaihp;

import com.google.crypto.tink.apps.paymentmethodtoken.GooglePaymentsPublicKeysManager;
import com.google.crypto.tink.apps.paymentmethodtoken.PaymentMethodTokenRecipient;
import org.json.JSONObject;

import java.nio.charset.StandardCharsets;

/**
 * Small stdin/stdout adapter around Google's official Tink ECv2 implementation.
 * The private key is read only from the process environment and never logged.
 */
public final class GooglePayEcv2Verifier {
    private GooglePayEcv2Verifier() {}

    public static void main(String[] args) {
        try {
            String merchantId = requiredEnv("GOOGLE_PAY_MERCHANT_ID");
            String privateKey = requiredEnv("GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64");
            String environment = System.getenv().getOrDefault("GOOGLE_PAY_ECV2_ENV", "TEST")
                    .trim().toUpperCase();

            PaymentMethodTokenRecipient.Builder builder =
                    new PaymentMethodTokenRecipient.Builder()
                            .fetchSenderVerifyingKeysWith(
                                    "PRODUCTION".equals(environment)
                                            ? GooglePaymentsPublicKeysManager.INSTANCE_PRODUCTION
                                            : GooglePaymentsPublicKeysManager.INSTANCE_TEST)
                            .recipientId("merchant:" + merchantId)
                            .protocolVersion("ECv2")
                            .addRecipientPrivateKey(privateKey);

            String secondaryKey = System.getenv(
                    "GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64_SECONDARY");
            if (secondaryKey != null && !secondaryKey.isBlank()) {
                builder.addRecipientPrivateKey(secondaryKey.trim());
            }

            byte[] input = System.in.readAllBytes();
            JSONObject request = new JSONObject(
                    new String(input, StandardCharsets.UTF_8));
            String sealedPayload = request.getJSONObject("payload").toString();
            String plaintext = builder.build().unseal(sealedPayload);
            System.out.print(plaintext);
        } catch (Exception exception) {
            // Never print cryptographic inputs, private keys, or provider exception details.
            System.err.println("ECv2 verification/decryption failed");
            System.exit(1);
        }
    }

    private static String requiredEnv(String name) {
        String value = System.getenv(name);
        if (value == null || value.isBlank()) {
            throw new IllegalStateException("Required configuration is missing");
        }
        return value.trim();
    }
}
