package ai.knowweave.app;

import static org.junit.Assert.*;

import android.webkit.JavascriptInterface;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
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

    @Test
    public void apkUpdateUrlAllowsOnlyHttpsAllowlistedReleaseHostsWithNonEmptyPath() {
        // All 8 trusted release hosts over HTTPS with real paths must pass
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://github.com/owner/knowweave/releases/download/v0.4.1/KnowWeave-0.4.1.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://api.github.com/repos/owner/knowweave/releases/latest"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://objects.githubusercontent.com/github-production-release-asset-2e65be/1234/app.apk?X-Amz-Algorithm=AWS4-HMAC-SHA256"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://release-assets.githubusercontent.com/github-production-release-asset/1234/KnowWeave.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://github-releases.githubusercontent.com/1234/KnowWeave.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://raw.githubusercontent.com/owner/knowweave/main/releases/KnowWeave.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://cdn.jsdelivr.net/gh/owner/knowweave@v0.4.1/KnowWeave.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://fastly.jsdelivr.net/gh/owner/knowweave@v0.4.1/KnowWeave.apk"));
        assertTrue(MainActivity.isAllowedApkUpdateUrl("https://GITHUB.COM:443/owner/knowweave/releases/download/v0.4.1/app.apk"));

        // Cleartext HTTP must be rejected even on allowlisted domains
        assertFalse(MainActivity.isAllowedApkUpdateUrl("http://github.com/owner/knowweave/releases/download/v0.4.1/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("http://cdn.jsdelivr.net/gh/owner/knowweave/app.apk"));

        // IP literals, loopback, private LAN, and localhost must be rejected
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://127.0.0.1/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://192.168.1.5/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://10.0.2.2/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://140.82.114.4/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://[::1]/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://localhost/KnowWeave.apk"));

        // Arbitrary, evil, spoofed subdomain, trailing-dot, and non-443 ports must be rejected
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://evil.example/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://evil.github.com/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com.evil.example/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com./owner/repo/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com:8443/owner/repo/app.apk"));

        // UserInfo phishing and empty/root paths must be rejected
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://user@github.com/owner/repo/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://user:pass@github.com/owner/repo/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com@evil.example/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("https://github.com/"));

        // Dangerous schemes & null/blank/malformed inputs must be rejected
        assertFalse(MainActivity.isAllowedApkUpdateUrl("javascript:alert(1)"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("file:///data/local/tmp/KnowWeave.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("data:application/vnd.android.package-archive;base64,AAAA"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("content://ai.knowweave.app.fileprovider/apk_updates/app.apk"));
        assertFalse(MainActivity.isAllowedApkUpdateUrl(null));
        assertFalse(MainActivity.isAllowedApkUpdateUrl(""));
        assertFalse(MainActivity.isAllowedApkUpdateUrl("   "));
    }

    @Test
    public void sanitizeApkFileNameBlocksTraversalAndEnforcesApkExtension() {
        assertEquals("KnowWeave-v0.4.1-release.apk", MainActivity.sanitizeApkFileName("KnowWeave-v0.4.1-release.apk"));
        assertEquals("KnowWeave-0.4.1.apk", MainActivity.sanitizeApkFileName("KnowWeave-0.4.1"));
        assertEquals("KnowWeave-0.4.1.apk", MainActivity.sanitizeApkFileName("KnowWeave-0.4.1.APK"));

        // Traversal attempts must never contain "..", "/", or "\\" and must end with ".apk"
        String unixTrav = MainActivity.sanitizeApkFileName("../../etc/passwd");
        assertEquals("passwd.apk", unixTrav);
        assertFalse(unixTrav.contains(".."));
        assertFalse(unixTrav.contains("/"));

        String winTrav = MainActivity.sanitizeApkFileName("..\\..\\evil.apk");
        assertEquals("evil.apk", winTrav);
        assertFalse(winTrav.contains(".."));
        assertFalse(winTrav.contains("\\"));

        String embeddedDots = MainActivity.sanitizeApkFileName("knowweave..0.4..1.apk");
        assertFalse(embeddedDots.contains(".."));
        assertTrue(embeddedDots.endsWith(".apk"));
        assertTrue(embeddedDots.matches("^[A-Za-z0-9._-]+\\.apk$"));

        String dirtyChars = MainActivity.sanitizeApkFileName("KnowWeave v0.4 (arm64)!.apk");
        assertTrue(dirtyChars.matches("^[A-Za-z0-9._-]+\\.apk$"));
        assertTrue(dirtyChars.endsWith(".apk"));

        // Degenerate inputs must fall back to default safe name
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName(null));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName(""));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName("   "));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName(".."));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName("../../../"));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName(".apk"));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName("..apk"));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName("---.apk"));
        assertEquals("KnowWeave-update.apk", MainActivity.sanitizeApkFileName("中文包.apk"));
    }

    @Test
    public void nativeBridgeExposesRequiredApkUpdateJavascriptInterfaces() throws Exception {
        Class<?> bridgeCls = MainActivity.KnowWeaveNativeBridge.class;
        Method[] methods = new Method[]{
            bridgeCls.getDeclaredMethod("getAppVersion"),
            bridgeCls.getDeclaredMethod("canInstallUnknownApps"),
            bridgeCls.getDeclaredMethod("openInstallPermissionSettings"),
            bridgeCls.getDeclaredMethod("cancelApkDownload", String.class),
            bridgeCls.getDeclaredMethod("downloadAndInstallApk", String.class, String.class, String.class, String.class),
            bridgeCls.getDeclaredMethod("installStagedApk", String.class)
        };
        assertEquals(String.class, methods[0].getReturnType());
        assertEquals(boolean.class, methods[1].getReturnType());
        assertEquals(void.class, methods[2].getReturnType());
        assertEquals(void.class, methods[3].getReturnType());
        assertEquals(void.class, methods[4].getReturnType());
        assertEquals(boolean.class, methods[5].getReturnType());
        for (Method m : methods) {
            assertTrue("Method must be public: " + m.getName(), Modifier.isPublic(m.getModifiers()));
            assertTrue("Method must carry @JavascriptInterface: " + m.getName(), m.isAnnotationPresent(JavascriptInterface.class));
        }
    }

    @Test
    public void nativeBridgeExposesBackgroundThinkingKeepAliveInterfaces() throws Exception {
        Class<?> bridgeCls = MainActivity.KnowWeaveNativeBridge.class;
        Method setBg = bridgeCls.getDeclaredMethod("setBackgroundTaskActive", boolean.class, String.class);
        Method drain = bridgeCls.getDeclaredMethod("drainPendingStreamEvents");
        assertTrue(Modifier.isPublic(setBg.getModifiers()));
        assertTrue(setBg.isAnnotationPresent(JavascriptInterface.class));
        assertTrue(Modifier.isPublic(drain.getModifiers()));
        assertTrue(drain.isAnnotationPresent(JavascriptInterface.class));

        // Short metadata probes ("nsync_*") should not flash a foreground notification,
        // whereas AI streaming requests ("nreq_*") MUST keep the foreground service alive.
        assertTrue(MainActivity.isKeepAliveStreamReqId("nreq_1700000_abc12"));
        assertFalse(MainActivity.isKeepAliveStreamReqId("nsync_1700000_abc12"));
        assertFalse(MainActivity.isKeepAliveStreamReqId(""));
        assertFalse(MainActivity.isKeepAliveStreamReqId(null));
    }
}
