package ai.knowweave.app;

import static org.junit.Assert.*;

import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.junit.Test;

/**
 * Verifies Android API 23+ AES-256-GCM secret storage contract:
 * - Zero plaintext/base64 ("b64:") fallback on write or read
 * - Fail-closed when SecretKey is unavailable
 * - GCM authentication tag detects ciphertext or IV tampering
 */
public class SecurityContractTest {

    private static final SecretVaultCodec.Base64Codec JVM_B64 = new SecretVaultCodec.Base64Codec() {
        @Override
        public String encode(byte[] data) {
            return Base64.getEncoder().encodeToString(data);
        }

        @Override
        public byte[] decode(String encoded) {
            return Base64.getDecoder().decode(encoded);
        }
    };

    private static SecretKey generateTestAes256Key() throws Exception {
        KeyGenerator kg = KeyGenerator.getInstance("AES");
        kg.init(256);
        return kg.generateKey();
    }

    @Test
    public void minSupportedSdkIsApi23OrHigher() {
        assertTrue("minSdkVersion must be >= 23", SecretVaultCodec.MIN_SUPPORTED_SDK >= 23);
    }

    @Test
    public void encryptDecryptRoundTripUsesGcmPrefixOnly() throws Exception {
        SecretKey key = generateTestAes256Key();
        String secret = "kw-device-secret-token-2026-αβγ";
        String stored = SecretVaultCodec.encryptToGcm(key, secret, JVM_B64);

        assertNotNull(stored);
        assertTrue("Ciphertext must use gcm: prefix", stored.startsWith("gcm:"));
        assertFalse("Must never emit b64: plaintext prefix", stored.startsWith("b64:"));
        assertFalse("Must not contain plaintext secret", stored.contains(secret));

        String recovered = SecretVaultCodec.decryptFromGcm(key, stored, JVM_B64);
        assertEquals(secret, recovered);
    }

    @Test
    public void encryptFailsClosedWhenKeyIsNull() {
        assertNull(
            "Null SecretKey must fail closed instead of falling back to base64",
            SecretVaultCodec.encryptToGcm(null, "sensitive-api-key", JVM_B64)
        );
    }

    @Test
    public void decryptRejectsLegacyPlaintextB64AndMalformedValues() throws Exception {
        SecretKey key = generateTestAes256Key();
        String legacyB64 = "b64:" + JVM_B64.encode("legacy-plain-secret".getBytes(StandardCharsets.UTF_8));

        assertEquals("", SecretVaultCodec.decryptFromGcm(key, legacyB64, JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "plain-secret-value", JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:onlyonepart", JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:AAAA.BBBB.", JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "", JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(null, "gcm:AAAA.BBBB", JVM_B64));
    }

    @Test
    public void decryptRejectsTamperedCiphertextAndWrongKey() throws Exception {
        SecretKey key1 = generateTestAes256Key();
        SecretKey key2 = generateTestAes256Key();
        String stored = SecretVaultCodec.encryptToGcm(key1, "top-secret-payload", JVM_B64);
        assertNotNull(stored);

        // Wrong key must fail authentication and return empty string
        assertEquals("", SecretVaultCodec.decryptFromGcm(key2, stored, JVM_B64));

        // Flip a byte in the ciphertext portion
        String[] parts = stored.substring(4).split("\\.");
        byte[] cipherBytes = JVM_B64.decode(parts[1]);
        cipherBytes[0] ^= 0x5A;
        String tampered = "gcm:" + parts[0] + "." + JVM_B64.encode(cipherBytes);
        assertEquals("", SecretVaultCodec.decryptFromGcm(key1, tampered, JVM_B64));
    }

    @Test
    public void decryptRejectsInvalidIvLengthAndShortCiphertext() throws Exception {
        SecretKey key = generateTestAes256Key();
        byte[] validEnc = new byte[32];
        byte[] shortIv = new byte[8];
        byte[] longIv = new byte[16];
        byte[] validIv = new byte[12];
        byte[] shortEnc = new byte[15];

        // Non-12-byte IV must be rejected before GCMParameterSpec
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:" + JVM_B64.encode(shortIv) + "." + JVM_B64.encode(validEnc), JVM_B64));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:" + JVM_B64.encode(longIv) + "." + JVM_B64.encode(validEnc), JVM_B64));
        // Ciphertext shorter than 16-byte GCM authentication tag must be rejected
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:" + JVM_B64.encode(validIv) + "." + JVM_B64.encode(shortEnc), JVM_B64));
        // Even a JCE-valid 16-byte IV ciphertext must be rejected because contract mandates 12-byte IV
        javax.crypto.Cipher c = javax.crypto.Cipher.getInstance(SecretVaultCodec.CIPHER_TRANSFORMATION);
        c.init(javax.crypto.Cipher.ENCRYPT_MODE, key, new javax.crypto.spec.GCMParameterSpec(SecretVaultCodec.GCM_TAG_BITS, longIv));
        byte[] enc16 = c.doFinal("secret-with-16b-iv".getBytes(StandardCharsets.UTF_8));
        assertEquals("", SecretVaultCodec.decryptFromGcm(key, "gcm:" + JVM_B64.encode(longIv) + "." + JVM_B64.encode(enc16), JVM_B64));
    }

    @Test
    public void webViewFrameOriginAllowsOnlyExactCapacitorLocalhostAnd127001() {
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("http://localhost/", true));
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("http://localhost:80/", true));
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("https://localhost/index.html", false));
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("https://localhost:443/index.html", false));
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("capacitor://localhost/app", true));
        assertTrue(MainActivity.isAllowedWebViewFrameOrigin("http://127.0.0.1/", false));

        assertFalse(MainActivity.isAllowedWebViewFrameOrigin(null, false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("https://evil.example/course", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://localhost.evil.example/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://localhost./", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://localhost@evil.example/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://127.0.0.1:9999/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("https://localhost:8443/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("capacitor://localhost:8080/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://192.168.1.5:8765/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("http://127.0.0.2/", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("javascript:alert(1)", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("data:text/html,<script>alert(1)</script>", false));
        assertFalse(MainActivity.isAllowedWebViewFrameOrigin("file:///android_asset/index.html", false));

        assertTrue(MainActivity.isSameExactOrigin("http://localhost/notes", "http://localhost:80"));
        assertFalse(MainActivity.isSameExactOrigin("http://localhost:9999/notes", "http://localhost"));
        assertFalse(MainActivity.isSameExactOrigin("https://localhost/", "http://localhost"));
    }

    @Test
    public void blockedSubframeDocumentRequestBlocksCrossOriginIframesButAllowsNormalSubresources() {
        Map<String, String> iframeHdrs = new HashMap<>();
        iframeHdrs.put("Sec-Fetch-Dest", "iframe");
        iframeHdrs.put("Sec-Fetch-Mode", "navigate");

        Map<String, String> legacyHtmlHdrs = new HashMap<>();
        legacyHtmlHdrs.put("Accept", "text/html,application/xhtml+xml,*/*;q=0.8");

        Map<String, String> xhrHdrs = new HashMap<>();
        xhrHdrs.put("Sec-Fetch-Dest", "empty");
        xhrHdrs.put("Sec-Fetch-Mode", "cors");
        xhrHdrs.put("Accept", "application/json");

        // Cross-origin & rogue-port iframe loads MUST be blocked
        assertTrue(MainActivity.isBlockedSubframeDocumentRequest("https://ocw.mit.edu/course", false, iframeHdrs));
        assertTrue(MainActivity.isBlockedSubframeDocumentRequest("https://evil.example/phish", false, legacyHtmlHdrs));
        assertTrue(MainActivity.isBlockedSubframeDocumentRequest("http://192.168.1.5:8765/", false, iframeHdrs));
        assertTrue(MainActivity.isBlockedSubframeDocumentRequest("http://127.0.0.1:9999/rogue", false, iframeHdrs));

        // Same-origin Capacitor iframe stays allowed
        assertFalse(MainActivity.isBlockedSubframeDocumentRequest("http://localhost/frame.html", false, iframeHdrs));
        assertFalse(MainActivity.isBlockedSubframeDocumentRequest("http://127.0.0.1/frame.html", false, iframeHdrs));

        // Normal main-app API/LAN fetch subresources MUST NOT be falsely blocked
        assertFalse(MainActivity.isBlockedSubframeDocumentRequest("http://192.168.1.5:8765/api/health", false, xhrHdrs));
        assertFalse(MainActivity.isBlockedSubframeDocumentRequest("https://api.deepseek.com/v1/models", false, xhrHdrs));

        // Main-frame requests are not handled as subframe blocks
        assertFalse(MainActivity.isBlockedSubframeDocumentRequest("http://localhost/", true, Collections.emptyMap()));
    }
}
