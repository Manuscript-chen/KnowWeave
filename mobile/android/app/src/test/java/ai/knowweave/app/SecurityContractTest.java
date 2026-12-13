package ai.knowweave.app;

import static org.junit.Assert.*;

import java.nio.charset.StandardCharsets;
import java.util.Base64;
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
}
