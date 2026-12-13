package ai.knowweave.app;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyPermanentlyInvalidatedException;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.util.Log;
import android.view.View;
import android.view.Window;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.WebView;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;
import java.io.BufferedReader;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.ArrayList;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.json.JSONObject;

public class MainActivity extends BridgeActivity {
    private static final String TAG = "KnowWeaveMain";
    private static final String PREFS_NAME = "knowweave_native_store_v1";
    private static final String BOOT_PREFS_NAME = "knowweave_boot_guard_v1";
    private static final String KEY_ALIAS = "kw_keystore_aes_v1";
    private static final Object KEYSTORE_LOCK = new Object();
    private static final int MAX_CONSECUTIVE_BOOT_FAILURES = 2;
    private static final int MAX_RENDERER_RECOVERIES = 2;
    private static final int MAX_ERROR_BODY_BYTES = 16 * 1024;
    private static final String[] UI_LAYOUT_CACHE_KEYS = new String[]{
        "kw_corner_dial_v3",
        "kw_corner_dial_v8",
        "kw_corner_dial_v9",
        "kw_code_sheet_h_v1",
        "kw_insp_custom_w_v1",
        "kw_dsh_runner_mode_v1"
    };
    private static volatile long lastRendererRecoveryMs = 0L;
    private static volatile int sessionRendererRecoveries = 0;

    private final ExecutorService streamExecutor = Executors.newCachedThreadPool();
    private final ConcurrentHashMap<String, HttpURLConnection> activeStreams = new ConcurrentHashMap<>();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean interfacesAttached = new AtomicBoolean(false);
    private final AtomicBoolean listenerRegistered = new AtomicBoolean(false);
    private volatile boolean activityDestroyed = false;

    private SharedPreferences bootPrefs() {
        return getApplicationContext().getSharedPreferences(BOOT_PREFS_NAME, Context.MODE_PRIVATE);
    }

    private void recordBootAttempt() {
        try {
            SharedPreferences bp = bootPrefs();
            boolean prevPending = bp.getBoolean("boot_pending", false);
            int failures = bp.getInt("consecutive_failures", 0);
            boolean safeMode = bp.getBoolean("safe_mode", false);
            if (prevPending) {
                failures += 1;
                if (failures >= MAX_CONSECUTIVE_BOOT_FAILURES) {
                    safeMode = true;
                }
            }
            bp.edit()
                .putBoolean("boot_pending", true)
                .putInt("consecutive_failures", failures)
                .putBoolean("safe_mode", safeMode)
                .putLong("last_boot_ts", System.currentTimeMillis())
                .commit();
        } catch (Throwable t) {
            Log.w(TAG, "recordBootAttempt skipped", t);
        }
    }

    private void clearPendingOnCleanExit() {
        try {
            bootPrefs().edit().putBoolean("boot_pending", false).commit();
        } catch (Throwable ignored) {}
    }

    @Override
    protected void load() {
        // Attach JS bridges BEFORE Bridge.loadWebView() triggers webView.loadUrl(),
        // eliminating first-vs-second launch timing races with inline boot scripts.
        try {
            View rawWv = findViewById(com.getcapacitor.android.R.id.webview);
            if (rawWv instanceof WebView) {
                attachNativeInterfacesOnce((WebView) rawWv);
            }
        } catch (Throwable t) {
            Log.w(TAG, "Pre-load WebView lookup skipped", t);
        }

        if (listenerRegistered.compareAndSet(false, true)) {
            this.bridgeBuilder.addWebViewListener(new WebViewListener() {
                @Override
                public boolean onRenderProcessGone(WebView webView, RenderProcessGoneDetail detail) {
                    boolean didCrash = Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && detail != null && detail.didCrash();
                    Log.w(TAG, "WebView render process gone (didCrash=" + didCrash + "); recovering cleanly");
                    long now = SystemClock.uptimeMillis();
                    if (!activityDestroyed && !isFinishing() && !isDestroyed() && (now - lastRendererRecoveryMs) > 1500L) {
                        lastRendererRecoveryMs = now;
                        sessionRendererRecoveries += 1;
                        if (sessionRendererRecoveries > MAX_RENDERER_RECOVERIES) {
                            try {
                                bootPrefs().edit()
                                    .putBoolean("safe_mode", true)
                                    .putBoolean("boot_pending", false)
                                    .commit();
                            } catch (Throwable ignored) {}
                        }
                        mainHandler.post(() -> {
                            if (!activityDestroyed && !isFinishing() && !isDestroyed()) {
                                try {
                                    recreate();
                                } catch (Throwable t) {
                                    Log.e(TAG, "Activity recreate failed after renderer exit", t);
                                }
                            }
                        });
                    }
                    // Return true so Android never crashes the app process when WebView renderer is reclaimed in background.
                    return true;
                }
            });
        }

        super.load();

        if (this.bridge != null && this.bridge.getWebView() != null) {
            attachNativeInterfacesOnce(this.bridge.getWebView());
        }
    }

    private void attachNativeInterfacesOnce(WebView wv) {
        if (wv == null) return;
        if (interfacesAttached.compareAndSet(false, true)) {
            try {
                wv.addJavascriptInterface(new KnowWeaveNativeBridge(wv), "KnowWeaveNative");
            } catch (Throwable t) {
                interfacesAttached.set(false);
                Log.e(TAG, "Failed to attach native JS interfaces", t);
            }
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        activityDestroyed = false;
        recordBootAttempt();
        super.onCreate(savedInstanceState);

        View content = findViewById(android.R.id.content);
        if (content != null) {
            ViewCompat.setOnApplyWindowInsetsListener(content, (v, windowInsets) -> {
                Insets bars = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars()
                        | WindowInsetsCompat.Type.displayCutout()
                        | WindowInsetsCompat.Type.ime()
                );
                v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                return WindowInsetsCompat.CONSUMED;
            });
            ViewCompat.requestApplyInsets(content);
        }

        if (this.bridge != null && this.bridge.getWebView() != null) {
            attachNativeInterfacesOnce(this.bridge.getWebView());
        }
        applyInitialSystemBarsFromPrefs();
    }

    private static String resolveSkinBgHex(String skin, boolean isDark) {
        String sk = skin == null ? "atelier" : skin.trim().toLowerCase();
        switch (sk) {
            case "pure":
                return isDark ? "#0B0C0F" : "#FAFAFA";
            case "classic":
                return isDark ? "#12141B" : "#F9F9F6";
            case "atelier":
            default:
                return isDark ? "#15120F" : "#F6F2E9";
        }
    }

    private void applyInitialSystemBarsFromPrefs() {
        boolean isDark = false;
        String skin = "atelier";
        try {
            SharedPreferences sp = getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
            String raw = sp.getString("kv:kw_local_prefs_v1", null);
            if (raw == null || raw.isEmpty()) {
                raw = sp.getString("kw_local_prefs_v1", null);
            }
            if (raw != null && !raw.isEmpty()) {
                JSONObject obj = new JSONObject(raw);
                JSONObject ap = obj.optJSONObject("appearance");
                if (ap != null) {
                    String th = ap.optString("theme", "light");
                    if ("dark".equalsIgnoreCase(th)) isDark = true;
                    else if ("light".equalsIgnoreCase(th)) isDark = false;
                    String uiSkin = ap.optString("ui_skin", "atelier");
                    if (uiSkin != null && !uiSkin.isEmpty()) skin = uiSkin;
                }
            }
        } catch (Throwable ignored) {}
        applySystemBarColors(resolveSkinBgHex(skin, isDark), isDark);
    }

    private void applySystemBarColors(final String bgHex, final boolean isDark) {
        mainHandler.post(() -> {
            if (activityDestroyed || isFinishing()) return;
            int parsedColor = isDark ? Color.parseColor("#15120F") : Color.parseColor("#F6F2E9");
            if (bgHex != null) {
                String clean = bgHex.trim();
                if (!clean.isEmpty()) {
                    try {
                        if (clean.length() == 4 && clean.startsWith("#")) {
                            char r = clean.charAt(1);
                            char g = clean.charAt(2);
                            char b = clean.charAt(3);
                            clean = "#" + r + r + g + g + b + b;
                        }
                        parsedColor = Color.parseColor(clean);
                    } catch (Throwable ignored) {}
                }
            }
            try {
                Window window = getWindow();
                if (window == null) return;
                window.clearFlags(
                    WindowManager.LayoutParams.FLAG_TRANSLUCENT_STATUS
                        | WindowManager.LayoutParams.FLAG_TRANSLUCENT_NAVIGATION
                );
                window.addFlags(WindowManager.LayoutParams.FLAG_DRAWS_SYSTEM_BAR_BACKGROUNDS);
                window.setStatusBarColor(parsedColor);
                window.setNavigationBarColor(parsedColor);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    window.setNavigationBarDividerColor(parsedColor);
                }
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                    window.setStatusBarContrastEnforced(false);
                    window.setNavigationBarContrastEnforced(false);
                }
                View decor = window.getDecorView();
                if (decor != null) {
                    decor.setBackgroundColor(parsedColor);
                    WindowInsetsControllerCompat controller = WindowCompat.getInsetsController(window, decor);
                    if (controller != null) {
                        controller.setAppearanceLightStatusBars(!isDark);
                        controller.setAppearanceLightNavigationBars(!isDark);
                    }
                }
                View content = findViewById(android.R.id.content);
                if (content != null) {
                    content.setBackgroundColor(parsedColor);
                }
                if (bridge != null && bridge.getWebView() != null) {
                    bridge.getWebView().setBackgroundColor(parsedColor);
                }
            } catch (Throwable t) {
                Log.w(TAG, "applySystemBarColors failed", t);
            }
        });
    }

    @Override
    public void onPause() {
        // Normal backgrounding / pause never counts as an unclean startup crash.
        clearPendingOnCleanExit();
        super.onPause();
    }

    @Override
    public void onStop() {
        clearPendingOnCleanExit();
        super.onStop();
    }

    @Override
    public void onSaveInstanceState(Bundle outState) {
        try {
            super.onSaveInstanceState(outState);
        } catch (NullPointerException npe) {
            Log.w(TAG, "Skipped Bridge.saveInstanceState because bridge is null");
        } catch (Throwable t) {
            Log.w(TAG, "onSaveInstanceState fallback", t);
        }
    }

    @Override
    public void onRestart() {
        if (this.bridge != null) {
            super.onRestart();
        } else {
            try {
                super.onRestart();
            } catch (NullPointerException ignored) {
                recreate();
            }
        }
    }

    @Override
    public void onDetachedFromWindow() {
        if (this.bridge != null && (isFinishing() || isDestroyed())) {
            try {
                super.onDetachedFromWindow();
            } catch (Throwable t) {
                Log.w(TAG, "Ignored error during onDetachedFromWindow", t);
            }
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (activityDestroyed || isFinishing() || isDestroyed()) return;
        if (this.bridge != null && this.bridge.getWebView() != null) {
            final WebView wv = this.bridge.getWebView();
            try {
                wv.evaluateJavascript(
                    "(function(){try{return window.__kwHandleAndroidBack?Boolean(window.__kwHandleAndroidBack()):false;}catch(e){return false;}})()",
                    val -> {
                        if (!"true".equals(val)) {
                            mainHandler.post(() -> {
                                if (activityDestroyed || isFinishing() || isDestroyed()) return;
                                clearPendingOnCleanExit();
                                moveTaskToBack(true);
                            });
                        }
                    }
                );
                return;
            } catch (Throwable t) {
                Log.w(TAG, "Back JS evaluation failed", t);
            }
        }
        clearPendingOnCleanExit();
        moveTaskToBack(true);
    }

    @Override
    public void onDestroy() {
        activityDestroyed = true;
        clearPendingOnCleanExit();
        mainHandler.removeCallbacksAndMessages(null);

        // Disconnect active HTTP streams off the main UI thread (prevents NetworkOnMainThreadException).
        if (!activeStreams.isEmpty()) {
            final List<HttpURLConnection> toClose = new ArrayList<>(activeStreams.values());
            activeStreams.clear();
            Thread cleanup = new Thread(() -> {
                for (HttpURLConnection conn : toClose) {
                    try {
                        conn.disconnect();
                    } catch (Throwable ignored) {}
                }
            }, "kw-stream-cleanup");
            cleanup.setDaemon(true);
            cleanup.start();
        }
        try {
            streamExecutor.shutdownNow();
        } catch (Throwable ignored) {}

        super.onDestroy();
    }

    private static final SecretVaultCodec.Base64Codec ANDROID_B64 = new SecretVaultCodec.Base64Codec() {
        @Override
        public String encode(byte[] data) {
            return Base64.encodeToString(data, Base64.NO_WRAP);
        }

        @Override
        public byte[] decode(String encoded) {
            return Base64.decode(encoded, Base64.NO_WRAP);
        }
    };

    private static boolean isKeyPermanentlyInvalidated(Throwable t) {
        Throwable cur = t;
        while (cur != null) {
            if (cur instanceof KeyPermanentlyInvalidatedException) return true;
            cur = cur.getCause();
        }
        return false;
    }

    private SecretKey getOrCreateSecretKey(boolean forceRegenerate) throws Exception {
        synchronized (KEYSTORE_LOCK) {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            if (forceRegenerate && ks.containsAlias(KEY_ALIAS)) {
                try {
                    ks.deleteEntry(KEY_ALIAS);
                } catch (Throwable ignored) {}
            }
            if (!forceRegenerate && ks.containsAlias(KEY_ALIAS)) {
                try {
                    KeyStore.Entry entry = ks.getEntry(KEY_ALIAS, null);
                    if (entry instanceof KeyStore.SecretKeyEntry) {
                        SecretKey existing = ((KeyStore.SecretKeyEntry) entry).getSecretKey();
                        if (existing != null) return existing;
                    }
                    throw new IllegalStateException("KeyStore alias exists but did not yield a SecretKey");
                } catch (Throwable t) {
                    if (isKeyPermanentlyInvalidated(t)) {
                        Log.w(TAG, "KeyStore entry permanently invalidated; regenerating alias", t);
                        try {
                            ks.deleteEntry(KEY_ALIAS);
                        } catch (Throwable ignored) {}
                    } else {
                        // Never delete KEY_ALIAS on transient KeyStore errors; fail closed so existing encrypted secrets remain intact.
                        Log.w(TAG, "Transient KeyStore read error; preserving existing key alias", t);
                        if (t instanceof Exception) throw (Exception) t;
                        throw new RuntimeException(t);
                    }
                }
            }
            KeyGenerator kg = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            KeyGenParameterSpec spec = new KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build();
            kg.init(spec);
            return kg.generateKey();
        }
    }

    public class KnowWeaveNativeBridge {
        private final WebView webView;

        KnowWeaveNativeBridge(WebView wv) {
            this.webView = wv;
        }

        private SharedPreferences prefs() {
            return getApplicationContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        }

        @JavascriptInterface
        public void markBootReady() {
            try {
                sessionRendererRecoveries = 0;
                bootPrefs().edit()
                    .putBoolean("boot_pending", false)
                    .putInt("consecutive_failures", 0)
                    .commit();
            } catch (Throwable ignored) {}
        }

        @JavascriptInterface
        public void setSystemBars(String bgHex, boolean isDark) {
            applySystemBarColors(bgHex, isDark);
        }

        @JavascriptInterface
        public String getBootDiagnostics() {
            try {
                SharedPreferences bp = bootPrefs();
                JSONObject obj = new JSONObject();
                obj.put("safeMode", bp.getBoolean("safe_mode", false));
                obj.put("consecutiveFailures", bp.getInt("consecutive_failures", 0));
                obj.put("rendererRecoveries", sessionRendererRecoveries);
                obj.put("maxRendererRecoveries", MAX_RENDERER_RECOVERIES);
                obj.put("sdkInt", Build.VERSION.SDK_INT);
                obj.put("platform", "android");
                return obj.toString();
            } catch (Throwable t) {
                return "{\"safeMode\":false,\"consecutiveFailures\":0,\"platform\":\"android\"}";
            }
        }

        @JavascriptInterface
        public void setSafeMode(boolean enabled) {
            try {
                SharedPreferences.Editor ed = bootPrefs().edit().putBoolean("safe_mode", enabled);
                if (!enabled) {
                    ed.putInt("consecutive_failures", 0).putBoolean("boot_pending", false);
                    sessionRendererRecoveries = 0;
                }
                ed.commit();
            } catch (Throwable ignored) {}
        }

        @JavascriptInterface
        public boolean resetUiLayoutCache() {
            try {
                SharedPreferences.Editor ed = prefs().edit();
                for (String k : UI_LAYOUT_CACHE_KEYS) {
                    ed.remove("kv:" + k);
                }
                return ed.commit();
            } catch (Throwable t) {
                return false;
            }
        }

        @JavascriptInterface
        public boolean backupAndResetCorruptConfig(String key) {
            if (key == null || key.isEmpty()) return false;
            try {
                SharedPreferences p = prefs();
                String existing = p.getString("kv:" + key, "");
                SharedPreferences.Editor ed = p.edit();
                if (existing != null && !existing.isEmpty()) {
                    ed.putString("corrupt_backup:" + key + ":" + System.currentTimeMillis(), existing);
                }
                ed.remove("kv:" + key);
                return ed.commit();
            } catch (Throwable t) {
                return false;
            }
        }

        @JavascriptInterface
        public void setItem(String key, String value) {
            if (key == null) return;
            try {
                SharedPreferences.Editor ed = prefs().edit();
                if (value == null) ed.remove("kv:" + key);
                else ed.putString("kv:" + key, value);
                ed.commit();
            } catch (Throwable t) {
                Log.w(TAG, "setItem failed", t);
            }
        }

        @JavascriptInterface
        public String getItem(String key) {
            if (key == null) return "";
            try {
                String v = prefs().getString("kv:" + key, "");
                return v != null ? v : "";
            } catch (Throwable t) {
                Log.w(TAG, "getItem failed", t);
                return "";
            }
        }

        @JavascriptInterface
        public boolean setSecret(String key, String plainText) {
            if (key == null) return false;
            try {
                SharedPreferences.Editor ed = prefs().edit();
                if (plainText == null || plainText.isEmpty()) {
                    ed.remove("sec:" + key);
                    return ed.commit();
                }
                // minSdkVersion = 23+: strictly require AndroidKeyStore AES-256-GCM; fail closed with zero plaintext fallback.
                // Delete/recreate KEY_ALIAS ONLY on KeyPermanentlyInvalidatedException; transient errors fail closed without wiping existing secrets.
                String packed = null;
                try {
                    SecretKey sk = getOrCreateSecretKey(false);
                    Cipher probe = Cipher.getInstance(SecretVaultCodec.CIPHER_TRANSFORMATION);
                    probe.init(Cipher.ENCRYPT_MODE, sk);
                    packed = SecretVaultCodec.encryptToGcm(sk, plainText, ANDROID_B64);
                } catch (Throwable firstErr) {
                    if (isKeyPermanentlyInvalidated(firstErr)) {
                        Log.w(TAG, "KeyStore key permanently invalidated in setSecret; regenerating alias", firstErr);
                        SecretKey sk = getOrCreateSecretKey(true);
                        packed = SecretVaultCodec.encryptToGcm(sk, plainText, ANDROID_B64);
                    } else {
                        Log.w(TAG, "Transient KeyStore failure in setSecret; failing closed without deleting key", firstErr);
                        return false;
                    }
                }
                if (packed == null) {
                    return false;
                }
                ed.putString("sec:" + key, packed);
                return ed.commit();
            } catch (Throwable t) {
                Log.w(TAG, "setSecret failed closed (AndroidKeyStore AES-GCM required)", t);
                return false;
            }
        }

        @JavascriptInterface
        public String getSecret(String key) {
            if (key == null) return "";
            try {
                String raw = prefs().getString("sec:" + key, "");
                if (raw == null || raw.isEmpty()) return "";
                SecretKey sk = getOrCreateSecretKey(false);
                return SecretVaultCodec.decryptFromGcm(sk, raw, ANDROID_B64);
            } catch (Throwable ignored) {}
            return "";
        }

        private void emitToJs(final String reqId, final String kind, final String payload) {
            if (webView == null || activityDestroyed || isFinishing() || isDestroyed()) return;
            final String safeReq = JSONObject.quote(reqId == null ? "" : reqId);
            final String safeKind = JSONObject.quote(kind == null ? "" : kind);
            final String safePayload = JSONObject.quote(payload == null ? "" : payload);
            mainHandler.post(() -> {
                if (activityDestroyed || isFinishing() || isDestroyed()) return;
                try {
                    String script = "window.__kwOnNativeStream&&window.__kwOnNativeStream(" + safeReq + "," + safeKind + "," + safePayload + ");";
                    webView.evaluateJavascript(script, null);
                } catch (Throwable ignored) {}
            });
        }

        @JavascriptInterface
        public void cancelStream(String reqId) {
            if (reqId == null) return;
            HttpURLConnection conn = activeStreams.remove(reqId);
            if (conn != null) {
                try {
                    streamExecutor.execute(() -> {
                        try {
                            conn.disconnect();
                        } catch (Throwable ignored) {}
                    });
                } catch (Throwable ignored) {}
            }
        }

        @JavascriptInterface
        public void startStream(final String reqId, final String urlStr, final String method, final String headersJson, final String body) {
            if (activityDestroyed || reqId == null || urlStr == null || urlStr.isEmpty()) return;
            try {
                streamExecutor.execute(() -> {
                    HttpURLConnection conn = null;
                    try {
                        URL url = new URL(urlStr);
                        String proto = url.getProtocol();
                        if (!"http".equalsIgnoreCase(proto) && !"https".equalsIgnoreCase(proto)) {
                            emitToJs(reqId, "error", "Unsupported URL scheme");
                            return;
                        }
                        conn = (HttpURLConnection) url.openConnection();
                        conn.setInstanceFollowRedirects(false);
                        HttpURLConnection prev = activeStreams.put(reqId, conn);
                        if (prev != null && prev != conn) {
                            try {
                                prev.disconnect();
                            } catch (Throwable ignored) {}
                        }
                        conn.setRequestMethod(method == null || method.isEmpty() ? "POST" : method);
                        conn.setConnectTimeout(15000);
                        conn.setReadTimeout(95000);
                        conn.setUseCaches(false);
                        if (headersJson != null && !headersJson.isEmpty()) {
                            JSONObject hdrs = new JSONObject(headersJson);
                            Iterator<String> keys = hdrs.keys();
                            while (keys.hasNext()) {
                                String hk = keys.next();
                                String hv = hdrs.optString(hk, "");
                                if (hk == null || hk.isEmpty()
                                    || hk.indexOf('\r') >= 0 || hk.indexOf('\n') >= 0
                                    || hv.indexOf('\r') >= 0 || hv.indexOf('\n') >= 0) {
                                    emitToJs(reqId, "error", "Invalid HTTP header");
                                    return;
                                }
                                conn.setRequestProperty(hk, hv);
                            }
                        }
                        if (body != null && !body.isEmpty() && !"GET".equalsIgnoreCase(conn.getRequestMethod())) {
                            conn.setDoOutput(true);
                            byte[] outBytes = body.getBytes(StandardCharsets.UTF_8);
                            try (OutputStream os = conn.getOutputStream()) {
                                os.write(outBytes);
                                os.flush();
                            }
                        }
                        int status = conn.getResponseCode();
                        boolean okStatus = status >= 200 && status < 300;
                        InputStream is = okStatus ? conn.getInputStream() : conn.getErrorStream();
                        if (!okStatus) {
                            String errBody = "";
                            if (is != null) {
                                ByteArrayOutputStream baos = new ByteArrayOutputStream();
                                byte[] buf = new byte[2048];
                                int totalRead = 0;
                                try (InputStream errIn = is) {
                                    int n;
                                    while (totalRead < MAX_ERROR_BODY_BYTES && (n = errIn.read(buf, 0, Math.min(buf.length, MAX_ERROR_BODY_BYTES - totalRead))) != -1) {
                                        baos.write(buf, 0, n);
                                        totalRead += n;
                                    }
                                }
                                errBody = new String(baos.toByteArray(), StandardCharsets.UTF_8).trim();
                            }
                            if (!activityDestroyed && activeStreams.get(reqId) == conn) {
                                emitToJs(reqId, "http_error", status + ":" + errBody);
                            }
                            return;
                        }
                        if (activityDestroyed || activeStreams.get(reqId) != conn) return;
                        emitToJs(reqId, "open", String.valueOf(status));
                        if (is != null) {
                            try (BufferedReader br = new BufferedReader(new InputStreamReader(is, StandardCharsets.UTF_8))) {
                                String line;
                                while ((line = br.readLine()) != null) {
                                    if (activityDestroyed || activeStreams.get(reqId) != conn) break;
                                    emitToJs(reqId, "line", line);
                                }
                            }
                        }
                        if (!activityDestroyed && activeStreams.get(reqId) == conn) {
                            emitToJs(reqId, "done", "");
                        }
                    } catch (Throwable e) {
                        if (!activityDestroyed && activeStreams.get(reqId) == conn) {
                            emitToJs(reqId, "error", e.getMessage() != null ? e.getMessage() : "手机网络断了，稍后再试");
                        }
                    } finally {
                        if (conn != null) {
                            activeStreams.remove(reqId, conn);
                            try {
                                conn.disconnect();
                            } catch (Throwable ignored) {}
                        }
                    }
                });
            } catch (Throwable t) {
                emitToJs(reqId, "error", "请求没发出去，再试一下");
            }
        }
    }
}
