package ai.knowweave.app;

import static org.junit.Assert.*;

import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import org.junit.Test;

/**
 * Verifies MainActivity lifecycle hardening & boot-guard invariants that prevent
 * second-launch / repeated-launch crashes on Android WebView + Capacitor.
 */
public class LaunchSafetyTest {

    @Test
    public void mainActivityOverridesCriticalLifecycleHooks() throws Exception {
        Class<?> cls = MainActivity.class;
        assertEquals(cls, cls.getDeclaredMethod("load").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onPause").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onStop").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onSaveInstanceState", android.os.Bundle.class).getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onRestart").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onDetachedFromWindow").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onDestroy").getDeclaringClass());
        assertEquals(cls, cls.getDeclaredMethod("onBackPressed").getDeclaringClass());
    }

    @Test
    public void nativeBridgeExposesRequiredBootGuardAndVaultMethods() throws Exception {
        Class<?> bridgeCls = MainActivity.KnowWeaveNativeBridge.class;
        String[] required = new String[]{
            "setItem", "getItem", "setSecret", "getSecret", "startStream", "cancelStream",
            "markBootReady", "getBootDiagnostics", "setSafeMode", "resetUiLayoutCache", "backupAndResetCorruptConfig"
        };
        for (String name : required) {
            boolean found = false;
            for (Method m : bridgeCls.getDeclaredMethods()) {
                if (m.getName().equals(name) && Modifier.isPublic(m.getModifiers())) {
                    found = true;
                    break;
                }
            }
            assertTrue("Missing public JS bridge method: " + name, found);
        }
    }
}
