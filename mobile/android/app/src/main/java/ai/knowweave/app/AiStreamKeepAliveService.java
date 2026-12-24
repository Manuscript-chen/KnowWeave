package ai.knowweave.app;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;
import android.util.Log;
import androidx.core.app.NotificationCompat;
import androidx.core.content.ContextCompat;

/**
 * Lightweight Android Foreground Service + PARTIAL_WAKE_LOCK keeping active AI thinking/streaming
 * sockets alive when the user switches apps or locks the screen (especially on MIUI/HyperOS/OEM ROMs).
 * Automatically stops as soon as all active AI streams finish, with a hard 10-minute wake-lock cap.
 */
public class AiStreamKeepAliveService extends Service {
    private static final String TAG = "KnowWeaveKeepAlive";
    public static final String CHANNEL_ID = "kw_ai_stream_bg_v1";
    public static final int NOTIFICATION_ID = 4109;
    public static final String ACTION_START = "ai.knowweave.app.action.START_AI_KEEPALIVE";
    public static final String ACTION_STOP = "ai.knowweave.app.action.STOP_AI_KEEPALIVE";
    public static final String EXTRA_STATUS_TEXT = "status_text";
    private static final long MAX_WAKELOCK_MS = 10L * 60L * 1000L;

    private PowerManager.WakeLock wakeLock;

    public static boolean start(Context ctx, String statusText) {
        if (ctx == null) return false;
        try {
            Context appCtx = ctx.getApplicationContext();
            Intent intent = new Intent(appCtx, AiStreamKeepAliveService.class);
            intent.setAction(ACTION_START);
            if (statusText != null && !statusText.trim().isEmpty()) {
                intent.putExtra(EXTRA_STATUS_TEXT, statusText.trim());
            }
            ContextCompat.startForegroundService(appCtx, intent);
            return true;
        } catch (Throwable t) {
            Log.w(TAG, "Unable to start AiStreamKeepAliveService", t);
            return false;
        }
    }

    public static void stop(Context ctx) {
        if (ctx == null) return;
        try {
            Context appCtx = ctx.getApplicationContext();
            Intent intent = new Intent(appCtx, AiStreamKeepAliveService.class);
            intent.setAction(ACTION_STOP);
            appCtx.stopService(intent);
        } catch (Throwable t) {
            Log.w(TAG, "Unable to stop AiStreamKeepAliveService", t);
        }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent != null ? intent.getAction() : ACTION_START;
        if (ACTION_STOP.equals(action)) {
            releaseWakeLock();
            stopForegroundCompat();
            stopSelf();
            return START_NOT_STICKY;
        }

        String status = intent != null ? intent.getStringExtra(EXTRA_STATUS_TEXT) : null;
        if (status == null || status.trim().isEmpty()) {
            status = "AI 正在后台思考回答，切回即可查看…";
        }
        ensureNotificationChannel();
        Notification notif = buildNotification(status);
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIFICATION_ID, notif, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC);
            } else {
                startForeground(NOTIFICATION_ID, notif);
            }
        } catch (Throwable t) {
            Log.w(TAG, "startForeground failed; stopping keep-alive service cleanly", t);
            releaseWakeLock();
            stopSelf();
            return START_NOT_STICKY;
        }
        acquireWakeLock();
        return START_NOT_STICKY;
    }

    private void ensureNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
        try {
            NotificationManager nm = (NotificationManager) getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null || nm.getNotificationChannel(CHANNEL_ID) != null) return;
            NotificationChannel ch = new NotificationChannel(
                CHANNEL_ID,
                "知络 AI 后台思考保活",
                NotificationManager.IMPORTANCE_LOW
            );
            ch.setDescription("在切换应用或息屏时保持 AI 思考与流式回答不中断");
            ch.setShowBadge(false);
            ch.setSound(null, null);
            ch.enableVibration(false);
            nm.createNotificationChannel(ch);
        } catch (Throwable t) {
            Log.w(TAG, "ensureNotificationChannel skipped", t);
        }
    }

    private Notification buildNotification(String statusText) {
        Intent launch = new Intent(this, MainActivity.class);
        launch.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        int piFlags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            piFlags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent pi = PendingIntent.getActivity(this, 0, launch, piFlags);
        return new NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("知络 KnowWeave")
            .setContentText(statusText)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(pi)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS)
            .build();
    }

    private void acquireWakeLock() {
        try {
            if (wakeLock == null) {
                PowerManager pm = (PowerManager) getSystemService(Context.POWER_SERVICE);
                if (pm != null) {
                    wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "KnowWeave:AiBgThinkLock");
                    wakeLock.setReferenceCounted(false);
                }
            }
            if (wakeLock != null) {
                wakeLock.acquire(MAX_WAKELOCK_MS);
            }
        } catch (Throwable t) {
            Log.w(TAG, "acquireWakeLock skipped", t);
        }
    }

    private void releaseWakeLock() {
        try {
            if (wakeLock != null && wakeLock.isHeld()) {
                wakeLock.release();
            }
        } catch (Throwable t) {
            Log.w(TAG, "releaseWakeLock skipped", t);
        }
    }

    private void stopForegroundCompat() {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_REMOVE);
            } else {
                stopForeground(true);
            }
        } catch (Throwable ignored) {}
    }

    @Override
    public void onDestroy() {
        releaseWakeLock();
        stopForegroundCompat();
        super.onDestroy();
    }
}
