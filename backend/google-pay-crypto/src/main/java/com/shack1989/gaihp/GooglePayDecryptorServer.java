package com.shack1989.gaihp;

import com.google.crypto.tink.apps.paymentmethodtoken.GooglePaymentsPublicKeysManager;
import com.google.crypto.tink.apps.paymentmethodtoken.PaymentMethodTokenRecipient;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.concurrent.Executors;

public final class GooglePayDecryptorServer {
  private static final int MAX_BODY_BYTES = 65536;
  private static final String ENVIRONMENT =
      System.getenv().getOrDefault("GOOGLE_PAY_ENVIRONMENT", "").trim().toUpperCase(Locale.ROOT);
  private static final GooglePaymentsPublicKeysManager KEY_MANAGER = createKeyManager();

  private GooglePayDecryptorServer() {}

  private static GooglePaymentsPublicKeysManager createKeyManager() {
    if (ENVIRONMENT.isEmpty() || "TEST".equals(ENVIRONMENT)) {
      return GooglePaymentsPublicKeysManager.INSTANCE_TEST;
    }
    if ("PRODUCTION".equals(ENVIRONMENT)) {
      return GooglePaymentsPublicKeysManager.INSTANCE_PRODUCTION;
    }
    throw new IllegalStateException("GOOGLE_PAY_ENVIRONMENT must be TEST or PRODUCTION");
  }

  public static void main(String[] args) throws IOException {
    KEY_MANAGER.refreshInBackground();
    HttpServer server = HttpServer.create(new InetSocketAddress("127.0.0.1", 18080), 0);
    server.createContext("/health", GooglePayDecryptorServer::handleHealth);
    server.createContext("/decrypt", GooglePayDecryptorServer::handleDecrypt);
    server.setExecutor(Executors.newFixedThreadPool(4));
    server.start();
  }

  private static void handleHealth(HttpExchange exchange) throws IOException {
    if (!"GET".equals(exchange.getRequestMethod())) {
      respond(exchange, 405, "{\"error\":\"Method not allowed\"}");
      return;
    }
    respond(exchange, 200, "{\"ok\":true}");
  }

  private static void handleDecrypt(HttpExchange exchange) throws IOException {
    if (!"POST".equals(exchange.getRequestMethod())) {
      respond(exchange, 405, "{\"error\":\"Method not allowed\"}");
      return;
    }
    byte[] body = exchange.getRequestBody().readNBytes(MAX_BODY_BYTES + 1);
    if (body.length == 0 || body.length > MAX_BODY_BYTES) {
      respond(exchange, 413, "{\"error\":\"Invalid payload size\"}");
      return;
    }
    String merchantId = System.getenv().getOrDefault("GOOGLE_PAY_MERCHANT_ID", "").trim();
    String privateKey = System.getenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8");
    String oldPrivateKey = System.getenv("GOOGLE_PAY_OLD_PRIVATE_KEY_PKCS8");
    if (merchantId.isEmpty() || privateKey == null || privateKey.isBlank()) {
      respond(exchange, 503, "{\"error\":\"Decryptor is not configured\"}");
      return;
    }
    try {
      PaymentMethodTokenRecipient.Builder builder =
          new PaymentMethodTokenRecipient.Builder()
              .fetchSenderVerifyingKeysWith(KEY_MANAGER)
              .recipientId("merchant:" + merchantId)
              .protocolVersion("ECv2")
              .addRecipientPrivateKey(privateKey.trim());
      if (oldPrivateKey != null && !oldPrivateKey.isBlank()) {
        builder.addRecipientPrivateKey(oldPrivateKey.trim());
      }
      String plaintext = builder.build().unseal(new String(body, StandardCharsets.UTF_8));
      respond(exchange, 200, plaintext);
    } catch (Exception exception) {
      // IOException from Google's key endpoint is retryable; cryptographic
      // verification/decryption failures are invalid client notifications.
      respond(exchange, hasIOExceptionCause(exception) ? 503 : 400,
          hasIOExceptionCause(exception)
              ? "{\"error\":\"Verification keys temporarily unavailable\"}"
              : "{\"error\":\"Unable to verify or decrypt ECv2 notification\"}");
    }
  }

  private static boolean hasIOExceptionCause(Throwable error) {
    Throwable current = error;
    for (int depth = 0; current != null && depth < 12; depth++, current = current.getCause()) {
      if (current instanceof IOException) {
        return true;
      }
    }
    return false;
  }

  private static void respond(HttpExchange exchange, int status, String message) throws IOException {
    byte[] response = message.getBytes(StandardCharsets.UTF_8);
    exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
    exchange.sendResponseHeaders(status, response.length);
    try (var output = exchange.getResponseBody()) {
      output.write(response);
    }
  }
}
