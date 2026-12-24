package ai.knowweave.app;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.provider.Settings;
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
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import androidx.core.content.FileProvider;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;
import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.BridgeWebViewClient;
import com.getcapacitor.WebViewListener;
import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import org.json.JSONArray;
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
    private static final int MAX_PENDING_STREAM_EVENTS = 60000;
    private static final int STREAM_FLUSH_BATCH_SIZE = 48;
    private static final String DEFAULT_BG_STATUS_TEXT = "AI 正在后台思考回答，切回即可查看…";

    static final class PendingStreamEvent {
        final String reqId;
        final String kind;
        final String payload;

        PendingStreamEvent(String reqId, String kind, String payload) {
            this.reqId = reqId == null ? "" : reqId;
            this.kind = kind == null ? "" : kind;
            this.payload = payload == null ? "" : payload;
        }
    }

    public static boolean isKeepAliveStreamReqId(String reqId) {
        return reqId != null && !reqId.isEmpty() && !reqId.startsWith("nsync_");
    }
    private static final String DEFAULT_APK_FILE_NAME = "KnowWeave-update.apk";
    private static final int MAX_APK_REDIRECT_HOPS = 5;
    private static final int APK_DOWNLOAD_BUFFER_BYTES = 32 * 1024;
    private static final long APK_PROGRESS_INTERVAL_MS = 150L;
    private static final long MAX_APK_DOWNLOAD_BYTES = 512L * 1024L * 1024L;
    private static final char[] HEX_DIGITS = "0123456789abcdef".toCharArray();
    private static final Set<String> ALLOWED_APK_UPDATE_HOSTS = Collections.unmodifiableSet(
        new HashSet<>(Arrays.asList(
            "github.com",
            "api.github.com",
            "objects.githubusercontent.com",
            "release-assets.githubusercontent.com",
            "github-releases.githubusercontent.com",
            "raw.githubusercontent.com",
            "cdn.jsdelivr.net",
            "fastly.jsdelivr.net"
        ))
    );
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
    private final ConcurrentLinkedQueue<PendingStreamEvent> pendingStreamEvents = new ConcurrentLinkedQueue<>();
    private final AtomicInteger pendingStreamEventCount = new AtomicInteger(0);
    private final AtomicBoolean flushStreamScheduled = new AtomicBoolean(false);
    private final AtomicBoolean jsBgTaskActive = new AtomicBoolean(false);
    private final AtomicBoolean fgServiceRunning = new AtomicBoolean(false);
    private volatile String bgStatusLabel = DEFAULT_BG_STATUS_TEXT;
    private volatile boolean activityPaused = false;
    private final ConcurrentHashMap<String, HttpURLConnection> activeApkDownloads = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, File> activeApkTempFiles = new ConcurrentHashMap<>();
    private final ConcurrentHashMap<String, AtomicBoolean> activeApkCancelFlags = new ConcurrentHashMap<>();
    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final AtomicBoolean interfacesAttached = new AtomicBoolean(false);
    private final AtomicBoolean listenerRegistered = new AtomicBoolean(false);
    private volatile WebView attachedWebView = null;
    private volatile boolean activityDestroyed = false;
    private volatile int safeTopDp = 0;
    private volatile int safeBottomDp = 0;
    private volatile int safeLeftDp = 0;
    private volatile int safeRightDp = 0;

    private static int normalizedPort(String lowScheme, int rawPort) {
        if (rawPort != -1) return rawPort;
        if ("http".equals(lowScheme)) return 80;
        if ("https".equals(lowScheme)) return 443;
        return -1;
    }

    /**
     * Strictly restricts WebView document/frame origins that may coexist with KnowWeaveNative
     * to the exact default local Capacitor app origin (localhost / 127.0.0.1 without rogue ports).
     */
    public static boolean isAllowedWebViewFrameOrigin(String url, boolean isMainFrame) {
        if (url == null) return false;
        String trimmed = url.trim();
        if (trimmed.isEmpty()) return false;
        try {
            URI uri = new URI(trimmed);
            String scheme = uri.getScheme();
            if (scheme == null) return false;
            String lowScheme = scheme.toLowerCase(Locale.ROOT);
            if (!"http".equals(lowScheme) && !"https".equals(lowScheme) && !"capacitor".equals(lowScheme)) {
                return false;
            }
            if (uri.getRawUserInfo() != null) {
                return false;
            }
            String host = uri.getHost();
            if (host == null || host.isEmpty()) return false;
            String lowHost = host.toLowerCase(Locale.ROOT);
            int port = uri.getPort();
            if ("capacitor".equals(lowScheme)) {
                return "localhost".equals(lowHost) && port == -1;
            }
            if (!"localhost".equals(lowHost) && !"127.0.0.1".equals(lowHost)) {
                return false;
            }
            int effPort = normalizedPort(lowScheme, port);
            return ("http".equals(lowScheme) && effPort == 80)
                || ("https".equals(lowScheme) && effPort == 443);
        } catch (Exception ignored) {
            return false;
        }
    }

    /**
     * Exact (scheme, host, effectivePort) origin equality check used to bind native bridge
     * calls strictly to the live Capacitor local origin.
     */
    public static boolean isSameExactOrigin(String urlA, String urlB) {
        if (urlA == null || urlB == null) return false;
        try {
            URI a = new URI(urlA.trim());
            URI b = new URI(urlB.trim());
            String sa = a.getScheme();
            String sb = b.getScheme();
            String ha = a.getHost();
            String hb = b.getHost();
            if (sa == null || sb == null || ha == null || hb == null) return false;
            if (a.getRawUserInfo() != null || b.getRawUserInfo() != null) return false;
            String lsa = sa.toLowerCase(Locale.ROOT);
            String lsb = sb.toLowerCase(Locale.ROOT);
            return lsa.equals(lsb)
                && ha.equalsIgnoreCase(hb)
                && normalizedPort(lsa, a.getPort()) == normalizedPort(lsb, b.getPort());
        } catch (Exception ignored) {
            return false;
        }
    }

    /**
     * Identifies third-party iframe/subframe navigation or document loads that must be blocked
     * with HTTP 403 while permitting normal main-app fetch/XHR/media subresources.
     */
    public static boolean isBlockedSubframeDocumentRequest(String url, boolean isMainFrame, Map<String, String> headers) {
        if (isMainFrame) return false;
        if (isAllowedWebViewFrameOrigin(url, false)) return false;

        String secFetchDest = "";
        String secFetchMode = "";
        String accept = "";
        if (headers != null) {
            for (Map.Entry<String, String> entry : headers.entrySet()) {
                String k = entry.getKey();
                if (k == null) continue;
                String v = entry.getValue() == null ? "" : entry.getValue().trim().toLowerCase(Locale.ROOT);
                if ("sec-fetch-dest".equalsIgnoreCase(k)) {
                    secFetchDest = v;
                } else if ("sec-fetch-mode".equalsIgnoreCase(k)) {
                    secFetchMode = v;
                } else if ("accept".equalsIgnoreCase(k)) {
                    accept = v;
                }
            }
        }
        if ("iframe".equals(secFetchDest)
            || "frame".equals(secFetchDest)
            || "fencedframe".equals(secFetchDest)
            || "embed".equals(secFetchDest)
            || "object".equals(secFetchDest)
            || "document".equals(secFetchDest)) {
            return true;
        }
        if ("navigate".equals(secFetchMode)) {
            return true;
        }
        if (secFetchDest.isEmpty() && (accept.contains("text/html") || accept.contains("application/xhtml+xml"))) {
            return true;
        }
        return false;
    }

    /**
     * Strictly validates APK update download URLs (and every redirect hop):
     * HTTPS-only, no userInfo, standard HTTPS port (-1 or 443), exact allowlisted release host,
     * and a non-empty non-root path. Rejects HTTP, IP literals, private/loopback hosts, and arbitrary domains.
     */
    public static boolean isAllowedApkUpdateUrl(String urlStr) {
        if (urlStr == null) return false;
        String trimmed = urlStr.trim();
        if (trimmed.isEmpty()) return false;
        try {
            URI uri = new URI(trimmed);
            if (uri.isOpaque()) return false;
            String scheme = uri.getScheme();
            if (scheme == null || !"https".equalsIgnoreCase(scheme)) {
                return false;
            }
            if (uri.getRawUserInfo() != null) {
                return false;
            }
            String rawAuthority = uri.getRawAuthority();
            if (rawAuthority == null || rawAuthority.isEmpty() || rawAuthority.indexOf('@') >= 0) {
                return false;
            }
            String host = uri.getHost();
            if (host == null || host.isEmpty()) {
                return false;
            }
            int port = uri.getPort();
            if (port != -1 && port != 443) {
                return false;
            }
            String lowHost = host.toLowerCase(Locale.ROOT);
            if (!ALLOWED_APK_UPDATE_HOSTS.contains(lowHost)) {
                return false;
            }
            String rawPath = uri.getRawPath();
            if (rawPath == null || rawPath.isEmpty() || "/".equals(rawPath)) {
                return false;
            }
            // Cross-check with java.net.URL to eliminate any URI/URL parser differential before openConnection().
            URL parsedUrl = new URL(trimmed);
            if (!"https".equalsIgnoreCase(parsedUrl.getProtocol())) {
                return false;
            }
            if (parsedUrl.getUserInfo() != null) {
                return false;
            }
            String urlHost = parsedUrl.getHost();
            if (urlHost == null || !lowHost.equals(urlHost.toLowerCase(Locale.ROOT))) {
                return false;
            }
            int urlPort = parsedUrl.getPort();
            if (urlPort != -1 && urlPort != 443) {
                return false;
            }
            return true;
        } catch (Exception ignored) {
            return false;
        }
    }

    /**
     * Sanitizes an APK filename to prevent path traversal and enforce a safe [A-Za-z0-9._-] basename ending with ".apk".
     */
    public static String sanitizeApkFileName(String rawName) {
        if (rawName == null) return DEFAULT_APK_FILE_NAME;
        String s = rawName.trim();
        if (s.isEmpty()) return DEFAULT_APK_FILE_NAME;
        int lastSep = Math.max(s.lastIndexOf('/'), s.lastIndexOf('\\'));
        if (lastSep >= 0) {
            s = s.substring(lastSep + 1);
        }
        StringBuilder sb = new StringBuilder(s.length());
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if ((c >= 'A' && c <= 'Z')
                || (c >= 'a' && c <= 'z')
                || (c >= '0' && c <= '9')
                || c == '.' || c == '_' || c == '-') {
                sb.append(c);
            }
        }
        String cleaned = sb.toString();
        while (cleaned.contains("..")) {
            cleaned = cleaned.replace("..", ".");
        }
        String stem = cleaned.toLowerCase(Locale.ROOT).endsWith(".apk")
            ? cleaned.substring(0, cleaned.length() - 4)
            : cleaned;
        int start = 0;
        while (start < stem.length()
            && (stem.charAt(start) == '.' || stem.charAt(start) == '_' || stem.charAt(start) == '-')) {
            start++;
        }
        stem = stem.substring(start);
        while (stem.endsWith(".")) {
            stem = stem.substring(0, stem.length() - 1);
        }
        if (stem.isEmpty()) {
            return DEFAULT_APK_FILE_NAME;
        }
        if (stem.length() > 116) {
            stem = stem.substring(0, 116);
            while (stem.endsWith(".")) {
                stem = stem.substring(0, stem.length() - 1);
            }
            if (stem.isEmpty()) {
                return DEFAULT_APK_FILE_NAME;
            }
        }
        return stem + ".apk";
    }

    private static String toHexLower(byte[] bytes) {
        char[] out = new char[bytes.length * 2];
        for (int i = 0; i < bytes.length; i++) {
            int v = bytes[i] & 0xFF;
            out[i * 2] = HEX_DIGITS[v >>> 4];
            out[i * 2 + 1] = HEX_DIGITS[v & 0x0F];
        }
        return new String(out);
    }

    private static boolean isHexSha256(String raw) {
        if (raw == null || raw.length() != 64) return false;
        for (int i = 0; i < 64; i++) {
            char c = raw.charAt(i);
            boolean isHex = (c >= '0' && c <= '9')
                || (c >= 'a' && c <= 'f')
                || (c >= 'A' && c <= 'F');
            if (!isHex) return false;
        }
        return true;
    }

    private static String quoteJsString(String raw) {
        return JSONObject.quote(raw == null ? "" : raw)
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029");
    }

    @SuppressWarnings("deprecation")
    private static PackageInfo getPackageInfoLegacy(PackageManager pm, String pkgName) throws PackageManager.NameNotFoundException {
        return pm.getPackageInfo(pkgName, 0);
    }

    private final class KnowWeaveWebViewClient extends BridgeWebViewClient {
        KnowWeaveWebViewClient(Bridge bridge) {
            super(bridge);
        }

        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            if (request != null) {
                Uri uri = request.getUrl();
                String urlStr = uri != null ? uri.toString() : "";
                boolean isMain = request.isForMainFrame();
                if (!isMain && isBlockedSubframeDocumentRequest(urlStr, false, request.getRequestHeaders())) {
                    Log.w(TAG, "Blocked cross-origin subframe document load in WebView: " + urlStr);
                    return new WebResourceResponse(
                        "text/plain",
                        "UTF-8",
                        403,
                        "Forbidden",
                        Collections.emptyMap(),
                        new ByteArrayInputStream(new byte[0])
                    );
                }
            }
            return super.shouldInterceptRequest(view, request);
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            if (request != null && !request.isForMainFrame()) {
                Uri uri = request.getUrl();
                String urlStr = uri != null ? uri.toString() : "";
                if (!isAllowedWebViewFrameOrigin(urlStr, false)) {
                    Log.w(TAG, "Blocked cross-origin subframe navigation in WebView: " + urlStr);
                    return true;
                }
            }
            return super.shouldOverrideUrlLoading(view, request);
        }
    }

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

        if (this.bridge != null) {
            this.bridge.setWebViewClient(new KnowWeaveWebViewClient(this.bridge));
            if (this.bridge.getWebView() != null) {
                attachNativeInterfacesOnce(this.bridge.getWebView());
            }
        }
    }

    private void attachNativeInterfacesOnce(WebView wv) {
        if (wv == null) return;
        attachedWebView = wv;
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

        Window window = getWindow();
        if (window != null) {
            WindowCompat.setDecorFitsSystemWindows(window, false);
        }

        View content = findViewById(android.R.id.content);
        if (content != null) {
            ViewCompat.setOnApplyWindowInsetsListener(content, (v, windowInsets) -> {
                Insets sys = windowInsets.getInsets(
                    WindowInsetsCompat.Type.systemBars()
                        | WindowInsetsCompat.Type.displayCutout()
                );
                Insets ime = windowInsets.getInsets(WindowInsetsCompat.Type.ime());
                boolean imeVisible = ime.bottom > 0;
                // True edge-to-edge: WebView draws full-bleed behind status & nav bars;
                // only reserve bottom container padding while the IME soft keyboard is visible.
                v.setPadding(0, 0, 0, Math.max(0, ime.bottom));
                float density = getResources().getDisplayMetrics().density;
                if (density <= 0f) density = 1f;
                safeTopDp = Math.max(0, Math.round(sys.top / density));
                safeBottomDp = imeVisible ? 0 : Math.max(0, Math.round(sys.bottom / density));
                safeLeftDp = Math.max(0, Math.round(sys.left / density));
                safeRightDp = Math.max(0, Math.round(sys.right / density));
                pushSafeAreaInsetsToWebView();
                return WindowInsetsCompat.CONSUMED;
            });
            ViewCompat.requestApplyInsets(content);
        }

        if (this.bridge != null && this.bridge.getWebView() != null) {
            attachNativeInterfacesOnce(this.bridge.getWebView());
        }
        applyInitialSystemBarsFromPrefs();
        pushSafeAreaInsetsToWebView();
    }

    private void pushSafeAreaInsetsToWebView() {
        final int top = safeTopDp;
        final int bottom = safeBottomDp;
        final int left = safeLeftDp;
        final int right = safeRightDp;
        mainHandler.post(() -> {
            if (activityDestroyed || isFinishing() || isDestroyed()) return;
            WebView wv = bridge != null ? bridge.getWebView() : null;
            if (wv == null) return;
            try {
                String js = "(function(){var s=document.documentElement&&document.documentElement.style;if(!s)return;"
                    + "s.setProperty('--kw-safe-top','" + top + "px');"
                    + "s.setProperty('--kw-safe-bottom','" + bottom + "px');"
                    + "s.setProperty('--kw-safe-left','" + left + "px');"
                    + "s.setProperty('--kw-safe-right','" + right + "px');})();";
                wv.evaluateJavascript(js, null);
            } catch (Throwable ignored) {}
        });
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
                WindowCompat.setDecorFitsSystemWindows(window, false);
                window.setStatusBarColor(Color.TRANSPARENT);
                window.setNavigationBarColor(Color.TRANSPARENT);
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    window.setNavigationBarDividerColor(Color.TRANSPARENT);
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

    private boolean hasActiveBackgroundWork() {
        if (jsBgTaskActive.get()) return true;
        for (String reqId : activeStreams.keySet()) {
            if (isKeepAliveStreamReqId(reqId)) return true;
        }
        return false;
    }

    private void syncKeepAliveService(String optionalLabel) {
        if (optionalLabel != null && !optionalLabel.trim().isEmpty()) {
            bgStatusLabel = optionalLabel.trim();
        }
        if (activityDestroyed || isFinishing() || isDestroyed()) {
            if (fgServiceRunning.compareAndSet(true, false)) {
                AiStreamKeepAliveService.stop(this);
            }
            return;
        }
        if (hasActiveBackgroundWork()) {
            if (fgServiceRunning.compareAndSet(false, true)) {
                if (!AiStreamKeepAliveService.start(this, bgStatusLabel)) {
                    fgServiceRunning.set(false);
                }
            }
        } else {
            if (fgServiceRunning.compareAndSet(true, false)) {
                AiStreamKeepAliveService.stop(this);
            }
        }
    }

    private void enqueueStreamEvent(final String reqId, final String kind, final String payload) {
        if (activityDestroyed || isFinishing() || isDestroyed()) return;
        boolean isTerminal = "done".equals(kind) || "http_error".equals(kind) || "error".equals(kind) || "open".equals(kind);
        if (!isTerminal && pendingStreamEventCount.get() >= MAX_PENDING_STREAM_EVENTS) {
            return;
        }
        pendingStreamEvents.add(new PendingStreamEvent(reqId, kind, payload));
        pendingStreamEventCount.incrementAndGet();
        if (!activityPaused) {
            scheduleStreamFlush();
        }
    }

    private void scheduleStreamFlush() {
        if (activityDestroyed || isFinishing() || isDestroyed() || activityPaused) return;
        if (flushStreamScheduled.compareAndSet(false, true)) {
            mainHandler.post(this::flushPendingStreamEventsOnMain);
        }
    }

    private void flushPendingStreamEventsOnMain() {
        flushStreamScheduled.set(false);
        if (activityDestroyed || isFinishing() || isDestroyed() || activityPaused) return;
        WebView wv = attachedWebView;
        if (wv == null && this.bridge != null) {
            wv = this.bridge.getWebView();
        }
        if (wv == null) return;

        JSONArray batch = new JSONArray();
        int drained = 0;
        while (drained < STREAM_FLUSH_BATCH_SIZE) {
            PendingStreamEvent ev = pendingStreamEvents.poll();
            if (ev == null) break;
            pendingStreamEventCount.decrementAndGet();
            try {
                JSONArray item = new JSONArray();
                item.put(ev.reqId);
                item.put(ev.kind);
                item.put(ev.payload);
                batch.put(item);
                drained++;
            } catch (Throwable ignored) {}
        }
        if (drained > 0) {
            try {
                String batchJson = batch.toString();
                String script = "(function(b){if(window.__kwOnNativeStreamBatch){window.__kwOnNativeStreamBatch(b);}else if(window.__kwOnNativeStream){for(var i=0;i<b.length;i++){var x=b[i];window.__kwOnNativeStream(x[0],x[1],x[2]);}}})(" + batchJson + ");";
                wv.evaluateJavascript(script, null);
            } catch (Throwable t) {
                Log.w(TAG, "flushPendingStreamEventsOnMain evaluateJavascript failed", t);
            }
        }
        if (!pendingStreamEvents.isEmpty() && !activityPaused) {
            scheduleStreamFlush();
        }
    }

    @Override
    public void onResume() {
        super.onResume();
        activityPaused = false;
        // 切回前台瞬间回放后台期间累积的全部原生流式事件，确保思考与回答一字不丢
        if (!pendingStreamEvents.isEmpty()) {
            scheduleStreamFlush();
        }
        syncKeepAliveService(null);
    }

    @Override
    public void onPause() {
        // 切后台前若正在流式思考，趁仍在 Activity 前台态确保保活前台服务已拉起（适配 Android 12-15 FGS 限制）
        if (hasActiveBackgroundWork()) {
            syncKeepAliveService(bgStatusLabel);
        }
        activityPaused = true;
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
        activityPaused = true;
        jsBgTaskActive.set(false);
        fgServiceRunning.set(false);
        AiStreamKeepAliveService.stop(this);
        pendingStreamEvents.clear();
        pendingStreamEventCount.set(0);
        clearPendingOnCleanExit();
        mainHandler.removeCallbacksAndMessages(null);

        for (AtomicBoolean flag : activeApkCancelFlags.values()) {
            flag.set(true);
        }
        activeApkCancelFlags.clear();

        // Disconnect active HTTP streams & APK downloads off the main UI thread (prevents NetworkOnMainThreadException).
        final List<HttpURLConnection> toClose = new ArrayList<>();
        if (!activeStreams.isEmpty()) {
            toClose.addAll(activeStreams.values());
            activeStreams.clear();
        }
        if (!activeApkDownloads.isEmpty()) {
            toClose.addAll(activeApkDownloads.values());
            activeApkDownloads.clear();
        }
        final List<File> tmpFilesToDelete = new ArrayList<>();
        if (!activeApkTempFiles.isEmpty()) {
            tmpFilesToDelete.addAll(activeApkTempFiles.values());
            activeApkTempFiles.clear();
        }
        if (!toClose.isEmpty() || !tmpFilesToDelete.isEmpty()) {
            Thread cleanup = new Thread(() -> {
                for (HttpURLConnection conn : toClose) {
                    try {
                        conn.disconnect();
                    } catch (Throwable ignored) {}
                }
                for (File tmp : tmpFilesToDelete) {
                    try {
                        if (tmp != null && tmp.exists()) {
                            tmp.delete();
                        }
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

    private void emitApkEventToJs(final String reqId, final String kind, final String payloadJson) {
        if (activityDestroyed || isFinishing() || isDestroyed()) return;
        final String safeReq = quoteJsString(reqId == null ? "" : reqId);
        final String safeKind = quoteJsString(kind == null ? "" : kind);
        final String safePayload = quoteJsString(payloadJson == null ? "{}" : payloadJson);
        mainHandler.post(() -> {
            if (activityDestroyed || isFinishing() || isDestroyed()) return;
            WebView wv = (bridge != null && bridge.getWebView() != null) ? bridge.getWebView() : attachedWebView;
            if (wv == null) return;
            try {
                String script = "window.__kwOnNativeApkUpdate&&window.__kwOnNativeApkUpdate("
                    + safeReq + "," + safeKind + "," + safePayload + ");";
                wv.evaluateJavascript(script, null);
            } catch (Throwable ignored) {}
        });
    }

    private void emitApkProgress(
        final String reqId,
        final long bytesDone,
        final long bytesTotal,
        final int pct,
        final long speedBps,
        final String mirrorLabel
    ) {
        try {
            JSONObject obj = new JSONObject();
            obj.put("bytesDone", Math.max(0L, bytesDone));
            obj.put("bytesTotal", Math.max(0L, bytesTotal));
            obj.put("pct", Math.max(0, Math.min(100, pct)));
            obj.put("speedBps", Math.max(0L, speedBps));
            obj.put("mirrorLabel", mirrorLabel == null ? "" : mirrorLabel);
            emitApkEventToJs(reqId, "progress", obj.toString());
        } catch (Throwable ignored) {}
    }

    private void emitApkError(final String reqId, final String code, final String message) {
        try {
            String safeCode = code == null ? "download_failed" : code;
            JSONObject obj = new JSONObject();
            obj.put("code", safeCode);
            obj.put("error_code", safeCode);
            obj.put("message", message == null ? "APK update failed" : message);
            emitApkEventToJs(reqId, "error", obj.toString());
        } catch (Throwable ignored) {}
    }

    private boolean canInstallUnknownAppsInternal() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                PackageManager pm = getPackageManager();
                return pm != null && pm.canRequestPackageInstalls();
            }
            return true;
        } catch (Throwable t) {
            Log.w(TAG, "canInstallUnknownAppsInternal failed", t);
            return false;
        }
    }

    private Intent buildApkInstallIntent(File apkFile) {
        Uri contentUri = FileProvider.getUriForFile(
            MainActivity.this,
            getPackageName() + ".fileprovider",
            apkFile
        );
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(contentUri, "application/vnd.android.package-archive");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        return intent;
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

        private boolean isTrustedWebViewOrigin() {
            if (activityDestroyed || webView == null) return false;
            String currentUrl = null;
            if (Looper.myLooper() == Looper.getMainLooper()) {
                try {
                    currentUrl = webView.getUrl();
                } catch (Throwable ignored) {}
            } else {
                final AtomicReference<String> urlRef = new AtomicReference<>(null);
                final CountDownLatch latch = new CountDownLatch(1);
                boolean posted = mainHandler.post(() -> {
                    try {
                        if (!activityDestroyed && webView != null) {
                            urlRef.set(webView.getUrl());
                        }
                    } catch (Throwable ignored) {
                    } finally {
                        latch.countDown();
                    }
                });
                if (!posted) return false;
                boolean completed = false;
                try {
                    completed = latch.await(500L, TimeUnit.MILLISECONDS);
                } catch (InterruptedException ie) {
                    Thread.currentThread().interrupt();
                    return false;
                }
                if (!completed) {
                    Log.w(TAG, "Timed out verifying live WebView origin; failing closed");
                    return false;
                }
                currentUrl = urlRef.get();
            }
            if (currentUrl == null || currentUrl.isEmpty()) {
                Log.w(TAG, "Rejected KnowWeaveNative call with empty live WebView URL (fail closed)");
                return false;
            }
            boolean allowed = isAllowedWebViewFrameOrigin(currentUrl, true);
            if (allowed && bridge != null) {
                String expectedLocalUrl = bridge.getLocalUrl();
                if (expectedLocalUrl != null && !expectedLocalUrl.isEmpty()) {
                    allowed = isSameExactOrigin(currentUrl, expectedLocalUrl);
                }
            }
            if (!allowed) {
                Log.w(TAG, "Rejected KnowWeaveNative call from untrusted origin: " + currentUrl);
            }
            return allowed;
        }

        @JavascriptInterface
        public void markBootReady() {
            if (!isTrustedWebViewOrigin()) return;
            try {
                sessionRendererRecoveries = 0;
                bootPrefs().edit()
                    .putBoolean("boot_pending", false)
                    .putInt("consecutive_failures", 0)
                    .commit();
            } catch (Throwable ignored) {}
            pushSafeAreaInsetsToWebView();
        }

        @JavascriptInterface
        public String getSafeAreaInsets() {
            if (!isTrustedWebViewOrigin()) return "{\"top\":0,\"bottom\":0,\"left\":0,\"right\":0}";
            return "{\"top\":" + safeTopDp + ",\"bottom\":" + safeBottomDp + ",\"left\":" + safeLeftDp + ",\"right\":" + safeRightDp + "}";
        }

        @JavascriptInterface
        public void setSystemBars(String bgHex, boolean isDark) {
            if (!isTrustedWebViewOrigin()) return;
            applySystemBarColors(bgHex, isDark);
            pushSafeAreaInsetsToWebView();
        }

        @JavascriptInterface
        public String getBootDiagnostics() {
            if (!isTrustedWebViewOrigin()) return "{}";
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
            if (!isTrustedWebViewOrigin()) return;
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
            if (!isTrustedWebViewOrigin()) return false;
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
            if (!isTrustedWebViewOrigin()) return false;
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
            if (!isTrustedWebViewOrigin()) return;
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
            if (!isTrustedWebViewOrigin()) return "";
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
            if (!isTrustedWebViewOrigin()) return false;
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
            if (!isTrustedWebViewOrigin()) return "";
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
            if (activityDestroyed || isFinishing() || isDestroyed()) return;
            enqueueStreamEvent(reqId, kind, payload);
        }

        @JavascriptInterface
        public void setBackgroundTaskActive(boolean active, String label) {
            if (!isTrustedWebViewOrigin()) return;
            jsBgTaskActive.set(active);
            syncKeepAliveService(active ? label : null);
        }

        @JavascriptInterface
        public void drainPendingStreamEvents() {
            if (!isTrustedWebViewOrigin()) return;
            if (!activityPaused && !pendingStreamEvents.isEmpty()) {
                scheduleStreamFlush();
            }
        }

        @JavascriptInterface
        public void cancelStream(String reqId) {
            if (!isTrustedWebViewOrigin()) return;
            if (reqId == null) return;
            HttpURLConnection conn = activeStreams.remove(reqId);
            syncKeepAliveService(null);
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
            if (!isTrustedWebViewOrigin()) return;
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
                        if (isKeepAliveStreamReqId(reqId)) {
                            syncKeepAliveService(null);
                        }
                        conn.setRequestMethod(method == null || method.isEmpty() ? "POST" : method);
                        conn.setConnectTimeout(15000);
                        conn.setReadTimeout(180000);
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
                        if (isKeepAliveStreamReqId(reqId)) {
                            syncKeepAliveService(null);
                        }
                    }
                });
            } catch (Throwable t) {
                emitToJs(reqId, "error", "请求没发出去，再试一下");
            }
        }

        @JavascriptInterface
        public String getAppVersion() {
            if (!isTrustedWebViewOrigin()) return "";
            try {
                PackageManager pm = getPackageManager();
                if (pm == null) return "";
                PackageInfo info;
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    info = pm.getPackageInfo(getPackageName(), PackageManager.PackageInfoFlags.of(0));
                } else {
                    info = getPackageInfoLegacy(pm, getPackageName());
                }
                return (info != null && info.versionName != null) ? info.versionName : "";
            } catch (Throwable t) {
                Log.w(TAG, "getAppVersion failed", t);
                return "";
            }
        }

        @JavascriptInterface
        public boolean canInstallUnknownApps() {
            if (!isTrustedWebViewOrigin()) return false;
            return canInstallUnknownAppsInternal();
        }

        @JavascriptInterface
        public void openInstallPermissionSettings() {
            if (!isTrustedWebViewOrigin()) return;
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
            mainHandler.post(() -> {
                if (activityDestroyed || isFinishing() || isDestroyed()) return;
                try {
                    Intent intent = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + getPackageName())
                    );
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    startActivity(intent);
                } catch (Throwable t) {
                    Log.w(TAG, "openInstallPermissionSettings failed", t);
                }
            });
        }

        @JavascriptInterface
        public void cancelApkDownload(String reqId) {
            if (!isTrustedWebViewOrigin()) return;
            if (reqId == null || reqId.isEmpty()) return;
            AtomicBoolean flag = activeApkCancelFlags.remove(reqId);
            if (flag != null) {
                flag.set(true);
            }
            final HttpURLConnection conn = activeApkDownloads.remove(reqId);
            final File tmpFile = activeApkTempFiles.remove(reqId);
            if (conn != null || tmpFile != null) {
                try {
                    streamExecutor.execute(() -> {
                        if (conn != null) {
                            try {
                                conn.disconnect();
                            } catch (Throwable ignored) {}
                        }
                        if (tmpFile != null) {
                            try {
                                if (tmpFile.exists()) {
                                    tmpFile.delete();
                                }
                            } catch (Throwable ignored) {}
                        }
                    });
                } catch (Throwable ignored) {}
            }
            emitApkEventToJs(reqId, "cancelled", "{\"cancelled\":true}");
        }

        @JavascriptInterface
        public void downloadAndInstallApk(final String reqId, final String urlStr, final String fileName, final String expectedSha256) {
            if (!isTrustedWebViewOrigin()) return;
            if (activityDestroyed || reqId == null || reqId.isEmpty()) return;
            if (!isAllowedApkUpdateUrl(urlStr)) {
                emitApkError(reqId, "url_not_allowed", "APK download URL must use HTTPS on an allowlisted release host");
                return;
            }
            final String safeName = sanitizeApkFileName(fileName);
            final AtomicBoolean cancelled = new AtomicBoolean(false);
            AtomicBoolean prevFlag = activeApkCancelFlags.put(reqId, cancelled);
            if (prevFlag != null) {
                prevFlag.set(true);
            }
            HttpURLConnection prevConn = activeApkDownloads.remove(reqId);
            if (prevConn != null) {
                try {
                    streamExecutor.execute(() -> {
                        try {
                            prevConn.disconnect();
                        } catch (Throwable ignored) {}
                    });
                } catch (Throwable ignored) {}
            }

            try {
                streamExecutor.execute(() -> {
                    HttpURLConnection conn = null;
                    File tmpFile = null;
                    boolean renamedToApk = false;
                    try {
                        File updatesDir = new File(getCacheDir(), "updates");
                        if (!updatesDir.exists() && !updatesDir.mkdirs()) {
                            emitApkError(reqId, "storage_error", "Failed to create APK updates cache directory");
                            return;
                        }
                        File apkFile = new File(updatesDir, safeName);
                        tmpFile = new File(updatesDir, safeName + ".tmp");
                        String canonicalDir = updatesDir.getCanonicalPath();
                        String canonicalTmp = tmpFile.getCanonicalPath();
                        String canonicalApk = apkFile.getCanonicalPath();
                        if (!canonicalTmp.startsWith(canonicalDir + File.separator)
                            || !canonicalApk.startsWith(canonicalDir + File.separator)) {
                            emitApkError(reqId, "invalid_path", "Resolved APK path escapes cache updates directory");
                            return;
                        }
                        if (tmpFile.exists()) {
                            tmpFile.delete();
                        }
                        activeApkTempFiles.put(reqId, tmpFile);

                        String currentUrl = urlStr.trim();
                        String activeHost = "";
                        int status = -1;
                        for (int hop = 0; hop <= MAX_APK_REDIRECT_HOPS; hop++) {
                            if (activityDestroyed || cancelled.get()) return;
                            if (!isAllowedApkUpdateUrl(currentUrl)) {
                                emitApkError(reqId, "url_not_allowed", "Redirect URL is not on an allowlisted HTTPS release host");
                                return;
                            }
                            URI currentUri = new URI(currentUrl);
                            activeHost = currentUri.getHost() != null
                                ? currentUri.getHost().toLowerCase(Locale.ROOT)
                                : "";

                            URL url = new URL(currentUrl);
                            conn = (HttpURLConnection) url.openConnection();
                            conn.setInstanceFollowRedirects(false);
                            conn.setRequestMethod("GET");
                            conn.setConnectTimeout(15000);
                            conn.setReadTimeout(30000);
                            conn.setUseCaches(false);
                            conn.setRequestProperty("Accept", "application/vnd.android.package-archive, application/octet-stream, */*");
                            conn.setRequestProperty("Accept-Encoding", "identity");

                            activeApkDownloads.put(reqId, conn);
                            if (activityDestroyed || cancelled.get()) {
                                return;
                            }

                            status = conn.getResponseCode();
                            boolean isRedirect = status == HttpURLConnection.HTTP_MOVED_PERM
                                || status == HttpURLConnection.HTTP_MOVED_TEMP
                                || status == HttpURLConnection.HTTP_SEE_OTHER
                                || status == 307
                                || status == 308;
                            if (isRedirect) {
                                String location = conn.getHeaderField("Location");
                                activeApkDownloads.remove(reqId, conn);
                                try {
                                    conn.disconnect();
                                } catch (Throwable ignored) {}
                                conn = null;

                                if (location == null || location.trim().isEmpty()) {
                                    emitApkError(reqId, "redirect_error", "Redirect response missing Location header");
                                    return;
                                }
                                if (hop >= MAX_APK_REDIRECT_HOPS) {
                                    emitApkError(reqId, "redirect_limit", "APK download exceeded maximum redirect hops");
                                    return;
                                }
                                URI nextUri = currentUri.resolve(location.trim());
                                String nextUrl = nextUri.toString();
                                if (!isAllowedApkUpdateUrl(nextUrl)) {
                                    emitApkError(reqId, "url_not_allowed", "Redirect target blocked by HTTPS allowlist");
                                    return;
                                }
                                currentUrl = nextUrl;
                                continue;
                            }
                            break;
                        }

                        if (activityDestroyed || cancelled.get()) return;
                        if (conn == null || status < 200 || status >= 300) {
                            emitApkError(reqId, "http_error", "APK download failed with HTTP " + status);
                            return;
                        }

                        long bytesTotal = -1L;
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                            bytesTotal = conn.getContentLengthLong();
                        } else {
                            String clHeader = conn.getHeaderField("Content-Length");
                            if (clHeader != null && !clHeader.trim().isEmpty()) {
                                try {
                                    bytesTotal = Long.parseLong(clHeader.trim());
                                } catch (NumberFormatException ignored) {
                                    bytesTotal = conn.getContentLength();
                                }
                            } else {
                                bytesTotal = conn.getContentLength();
                            }
                        }
                        if (bytesTotal > MAX_APK_DOWNLOAD_BYTES) {
                            emitApkError(reqId, "file_too_large", "APK exceeds maximum permitted size");
                            return;
                        }

                        MessageDigest sha256 = MessageDigest.getInstance("SHA-256");
                        long bytesDone = 0L;
                        long startUptimeMs = SystemClock.uptimeMillis();
                        long lastProgressMs = 0L;
                        long lastEmittedBytes = -1L;

                        try (InputStream in = conn.getInputStream();
                             FileOutputStream fos = new FileOutputStream(tmpFile, false)) {
                            byte[] buf = new byte[APK_DOWNLOAD_BUFFER_BYTES];
                            int n;
                            while ((n = in.read(buf)) != -1) {
                                if (activityDestroyed || cancelled.get()) {
                                    return;
                                }
                                bytesDone += n;
                                if (bytesDone > MAX_APK_DOWNLOAD_BYTES) {
                                    emitApkError(reqId, "file_too_large", "APK stream exceeded maximum permitted size");
                                    return;
                                }
                                fos.write(buf, 0, n);
                                sha256.update(buf, 0, n);

                                long nowMs = SystemClock.uptimeMillis();
                                if (lastProgressMs == 0L || (nowMs - lastProgressMs) >= APK_PROGRESS_INTERVAL_MS) {
                                    lastProgressMs = nowMs;
                                    lastEmittedBytes = bytesDone;
                                    long elapsedMs = Math.max(1L, nowMs - startUptimeMs);
                                    long speedBps = (bytesDone * 1000L) / elapsedMs;
                                    int pct = bytesTotal > 0L ? (int) Math.min(100L, (bytesDone * 100L) / bytesTotal) : 0;
                                    emitApkProgress(reqId, bytesDone, bytesTotal, pct, speedBps, activeHost);
                                }
                            }
                            fos.flush();
                        }

                        if (activityDestroyed || cancelled.get()) return;
                        if (bytesDone <= 0L) {
                            emitApkError(reqId, "empty_response", "Downloaded APK file is empty");
                            return;
                        }
                        if (bytesTotal > 0L && bytesDone < bytesTotal) {
                            emitApkError(reqId, "incomplete_download", "APK download ended prematurely");
                            return;
                        }
                        if (lastEmittedBytes != bytesDone) {
                            long elapsedMs = Math.max(1L, SystemClock.uptimeMillis() - startUptimeMs);
                            long speedBps = (bytesDone * 1000L) / elapsedMs;
                            int pct = bytesTotal > 0L ? (int) Math.min(100L, (bytesDone * 100L) / bytesTotal) : 100;
                            emitApkProgress(reqId, bytesDone, bytesTotal, pct, speedBps, activeHost);
                        }

                        JSONObject verifyingObj = new JSONObject();
                        verifyingObj.put("fileName", safeName);
                        verifyingObj.put("bytesDone", bytesDone);
                        emitApkEventToJs(reqId, "verifying", verifyingObj.toString());

                        String actualSha256 = toHexLower(sha256.digest());
                        String trimmedExpected = expectedSha256 != null ? expectedSha256.trim() : "";
                        if (isHexSha256(trimmedExpected)) {
                            String normalizedExpected = trimmedExpected.toLowerCase(Locale.ROOT);
                            boolean digestMatch = MessageDigest.isEqual(
                                actualSha256.getBytes(StandardCharsets.US_ASCII),
                                normalizedExpected.getBytes(StandardCharsets.US_ASCII)
                            );
                            if (!digestMatch) {
                                if (tmpFile.exists()) {
                                    tmpFile.delete();
                                }
                                emitApkError(reqId, "sha256_mismatch", "APK SHA-256 verification failed");
                                return;
                            }
                        }

                        if (activityDestroyed || cancelled.get()) return;
                        boolean renamed = tmpFile.renameTo(apkFile);
                        if (!renamed && apkFile.exists()) {
                            apkFile.delete();
                            renamed = tmpFile.renameTo(apkFile);
                        }
                        if (!renamed) {
                            emitApkError(reqId, "storage_error", "Failed to finalize downloaded APK");
                            return;
                        }
                        renamedToApk = true;
                        activeApkTempFiles.remove(reqId, tmpFile);

                        JSONObject readyObj = new JSONObject();
                        readyObj.put("fileName", safeName);
                        readyObj.put("sha256", actualSha256);

                        if (canInstallUnknownAppsInternal()) {
                            final Intent installIntent = buildApkInstallIntent(apkFile);
                            emitApkEventToJs(reqId, "installing", readyObj.toString());
                            mainHandler.post(() -> {
                                if (activityDestroyed || isFinishing() || isDestroyed()) return;
                                try {
                                    startActivity(installIntent);
                                } catch (Throwable t) {
                                    Log.w(TAG, "Failed to start APK installer activity", t);
                                    emitApkError(reqId, "install_failed", "Failed to open Android package installer");
                                }
                            });
                        } else {
                            emitApkEventToJs(reqId, "permission_required", readyObj.toString());
                        }
                    } catch (Throwable e) {
                        if (!activityDestroyed && !cancelled.get()) {
                            String msg = e.getMessage();
                            emitApkError(reqId, "download_failed", (msg != null && !msg.isEmpty()) ? msg : "APK download failed");
                        }
                    } finally {
                        if (conn != null) {
                            activeApkDownloads.remove(reqId, conn);
                            try {
                                conn.disconnect();
                            } catch (Throwable ignored) {}
                        }
                        activeApkCancelFlags.remove(reqId, cancelled);
                        if (tmpFile != null) {
                            activeApkTempFiles.remove(reqId, tmpFile);
                            if (!renamedToApk && tmpFile.exists()) {
                                try {
                                    tmpFile.delete();
                                } catch (Throwable ignored) {}
                            }
                        }
                    }
                });
            } catch (Throwable t) {
                activeApkCancelFlags.remove(reqId, cancelled);
                emitApkError(reqId, "download_failed", "Failed to schedule APK download task");
            }
        }

        @JavascriptInterface
        public boolean installStagedApk(String fileName) {
            if (!isTrustedWebViewOrigin()) return false;
            if (activityDestroyed || isFinishing() || isDestroyed()) return false;
            if (!canInstallUnknownAppsInternal()) return false;
            try {
                String safeName = sanitizeApkFileName(fileName);
                File updatesDir = new File(getCacheDir(), "updates");
                File apkFile = new File(updatesDir, safeName);
                String canonicalDir = updatesDir.getCanonicalPath();
                String canonicalApk = apkFile.getCanonicalPath();
                if (!canonicalApk.startsWith(canonicalDir + File.separator)) {
                    Log.w(TAG, "Rejected staged APK outside updates cache dir: " + fileName);
                    return false;
                }
                if (!apkFile.isFile() || apkFile.length() <= 0L) {
                    return false;
                }
                final Intent installIntent = buildApkInstallIntent(apkFile);
                return mainHandler.post(() -> {
                    if (activityDestroyed || isFinishing() || isDestroyed()) return;
                    try {
                        startActivity(installIntent);
                    } catch (Throwable t) {
                        Log.w(TAG, "installStagedApk startActivity failed", t);
                    }
                });
            } catch (Throwable t) {
                Log.w(TAG, "installStagedApk failed", t);
                return false;
            }
        }
    }
}
