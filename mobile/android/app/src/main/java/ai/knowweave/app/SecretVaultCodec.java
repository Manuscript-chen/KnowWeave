package ai.knowweave.app;

import java.nio.charset.StandardCharsets;
import javax.crypto.Cipher;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Pure AES-256-GCM secret payload codec for Android API 23+ (AndroidKeyStore).
 * Enforces fail-closed semantics with zero plaintext/base64 fallback.
 */
public final class SecretVaultCodec {
    public static final int MIN_SUPPORTED_SDK = 23;
    public static final String GCM_PREFIX = "gcm:";
    public static final String CIPHER_TRANSFORMATION = "AES/GCM/NoPadding";
    public static final int GCM_TAG_BITS = 128;

    public interface Base64Codec {
        String encode(byte[] data);
        byte[] decode(String encoded);
    }

    private SecretVaultCodec() {}

    /**
     * Encrypts plainText using AES-GCM with the provided SecretKey.
     * Returns "gcm:&lt;iv_b64&gt;.&lt;cipher_b64&gt;" or null (fail closed) on invalid input / missing key / cipher failure.
     */
    public static String encryptToGcm(SecretKey key, String plainText, Base64Codec b64) {
        if (key == null || plainText == null || plainText.isEmpty() || b64 == null) {
            return null;
        }
        try {
            Cipher cipher = Cipher.getInstance(CIPHER_TRANSFORMATION);
            cipher.init(Cipher.ENCRYPT_MODE, key);
            byte[] iv = cipher.getIV();
            if (iv == null || iv.length == 0) {
                return null;
            }
            byte[] enc = cipher.doFinal(plainText.getBytes(StandardCharsets.UTF_8));
            return GCM_PREFIX + b64.encode(iv) + "." + b64.encode(enc);
        } catch (Throwable t) {
            return null;
        }
    }

    /**
     * Decrypts a "gcm:&lt;iv_b64&gt;.&lt;cipher_b64&gt;" payload using AES-GCM.
     * Rejects any non-GCM format (no legacy plaintext fallback) and returns "" on any authentication/decryption error.
     */
    public static String decryptFromGcm(SecretKey key, String stored, Base64Codec b64) {
        if (key == null || stored == null || !stored.startsWith(GCM_PREFIX) || b64 == null) {
            return "";
        }
        try {
            String[] parts = stored.substring(GCM_PREFIX.length()).split("\\.", -1);
            if (parts.length != 2 || parts[0].isEmpty() || parts[1].isEmpty()) {
                return "";
            }
            byte[] iv = b64.decode(parts[0]);
            byte[] enc = b64.decode(parts[1]);
            if (iv == null || iv.length != 12 || enc == null || enc.length < 16) {
                return "";
            }
            Cipher cipher = Cipher.getInstance(CIPHER_TRANSFORMATION);
            cipher.init(Cipher.DECRYPT_MODE, key, new GCMParameterSpec(GCM_TAG_BITS, iv));
            byte[] dec = cipher.doFinal(enc);
            return new String(dec, StandardCharsets.UTF_8);
        } catch (Throwable t) {
            return "";
        }
    }
}
