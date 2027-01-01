package com.exteraplugins.proxy_manager;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.SystemClock;
import android.util.Log;
import android.view.HapticFeedbackConstants;
import com.exteragram.messenger.proxy.ProxyController;
import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;
import org.json.JSONArray;
import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.FileLoader;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.browser.Browser;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.RequestTimeDelegate;
import org.telegram.ui.LaunchActivity;
import org.telegram.utils.proxy.ProxySettings;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletionService;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorCompletionService;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import android.view.View;
import org.telegram.messenger.LocaleController;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.ActionBarMenu;
import org.telegram.ui.ActionBar.ActionBarMenuItem;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Cells.TextSettingsCell;
import org.telegram.ui.Components.RecyclerListView;
import androidx.recyclerview.widget.RecyclerView;

public class Main {
    private static volatile java.lang.reflect.Method sMcGetInputPeer;
    private static Object getInputPeerCompat(Object mc, long did) {
        if (mc == null) return null;
        try {
            if (sMcGetInputPeer == null) sMcGetInputPeer = org.telegram.messenger.MessagesController.class.getMethod("getInputPeer", long.class);
            return sMcGetInputPeer.invoke(mc, Long.valueOf(did));
        } catch (Throwable ignored) {}
        return null;
    }
    private static final String TAG = "ProxyManager";
    private static final int MAX_GEO_CACHE = 500;
    private static final java.util.concurrent.ConcurrentHashMap<String, String> GEO_CACHE = new java.util.concurrent.ConcurrentHashMap<String, String>();
    public static final String VERSION = "1.1.17";
    public static final int VERSION_CODE = 88;

    private static volatile boolean loaded = false;
    private static final java.util.concurrent.CopyOnWriteArrayList<XC_MethodHook.Unhook> sHooks = new java.util.concurrent.CopyOnWriteArrayList<XC_MethodHook.Unhook>();
    private static final ExecutorService sTcpPool = createBoundedPool(16, "PM-TCP");
    private static final ExecutorService sRealPool = createBoundedPool(6, "PM-Real");
    private static final ExecutorService sBgPool = createBoundedPool(4, "PM-BG");

    private static volatile boolean sPhotoViewerInit = false;
    private static Method sPvGetInstanceM = null;
    private static Method sPvIsVisibleM = null;
    private static Method sPvGetCurMsgM = null;
    private static volatile Method sChatGetDialogIdM = null;

    private static volatile boolean sFileLoaderInit = false;
    private static Field sFlLoadOpPathsF = null;
    private static Field sFlUploadOpPathsF = null;
    private static Field sFlUploadOpPathsEncF = null;

    private static volatile boolean sLoadOpInit = false;
    private static Field sLoadOpStateF = null;
    private static Field sLoadOpPausedF = null;
    private static Field sLoadOpParentF = null;
    private static Field sLoadOpBytesF = null;
    private static Field sLoadOpTotalF = null;

    private static volatile boolean sUploadOpInit = false;
    private static Field sUploadOpStartedF = null;
    private static Field sUploadOpStateF = null;
    private static Field sUploadOpTotalF = null;
    private static Field sUploadOpBytesF = null;

    private static ExecutorService createBoundedPool(int threads, final String prefix) {
        java.util.concurrent.ThreadPoolExecutor ex = new java.util.concurrent.ThreadPoolExecutor(
                threads, threads, 30L, TimeUnit.SECONDS,
                new java.util.concurrent.LinkedBlockingQueue<Runnable>(),
                new java.util.concurrent.ThreadFactory() {
                    private final java.util.concurrent.atomic.AtomicInteger idx = new java.util.concurrent.atomic.AtomicInteger(1);
                    @Override
                    public Thread newThread(Runnable r) {
                        Thread t = new Thread(r, prefix + "-" + idx.getAndIncrement());
                        t.setDaemon(true);
                        return t;
                    }
                });
        ex.allowCoreThreadTimeOut(true);
        return ex;
    }

    private static void putGeoCache(String key, String value) {
        if (key == null || value == null) return;
        if (GEO_CACHE.size() >= MAX_GEO_CACHE) {
            java.util.Iterator<String> it = ((java.util.Map<String, String>) GEO_CACHE).keySet().iterator();
            int toRemove = GEO_CACHE.size() - (MAX_GEO_CACHE - 100);
            while (it.hasNext() && toRemove > 0) {
                it.next();
                it.remove();
                toRemove--;
            }
        }
        GEO_CACHE.put(key, value);
    }

    public static volatile boolean autoConnectEnabled = true;
    private static volatile boolean internalApplyingProxy = false;
    private static volatile boolean lastKnownProxyEnabled = false;
    public static volatile Runnable onAutoConnectFallback = null;
    public static volatile Runnable onQuickSearchProxy = null;
    public static volatile Runnable onFilePickedCallback = null;
    public static volatile String lastPickedFileContent = "";

    public static void pySetQuickSearchCallback(Runnable cb) {
        onQuickSearchProxy = cb;
    }

    public static void triggerQuickSearchProxy(BaseFragment fragment) {
        try {
            if (onQuickSearchProxy != null) {
                onQuickSearchProxy.run();
            }
        } catch (Throwable t) {
            Log.e(TAG, "triggerQuickSearchProxy error", t);
        }
    }

    public static String httpGet(String urlStr) {
        HttpURLConnection conn = null;
        try {
            URL url = new URL(urlStr);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("GET");
            conn.setRequestProperty("User-Agent", "Mozilla/5.0 (Android; Telegram)");
            conn.setConnectTimeout(6000);
            conn.setReadTimeout(6000);
            if (conn.getResponseCode() == 200) {
                BufferedReader reader = new BufferedReader(new InputStreamReader(conn.getInputStream(), "UTF-8"));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) {
                    sb.append(line).append("\n");
                }
                reader.close();
                return sb.toString();
            }
        } catch (Throwable t) {
            Log.e(TAG, "httpGet failed for " + urlStr, t);
        } finally {
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }
        return null;
    }

    public static synchronized void load() {
        if (loaded) {
            Log.d(TAG, "DEX module already loaded v" + VERSION);
            return;
        }
        loaded = true;
        Log.d(TAG, "DEX module loaded v" + VERSION);
        try {
            lastKnownProxyEnabled = SharedConfig.isProxyEnabled();
        } catch (Throwable ignored) {}
        try {
            Method m = ConnectionsManager.class.getMethod("setProxySettings", boolean.class, ProxySettings.class);
            XC_MethodHook.Unhook u = XposedBridge.hookMethod(m, new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    try {
                        boolean enabled = (Boolean) param.args[0];
                        if (!enabled) {
                            lastKnownProxyEnabled = false;
                            return;
                        }
                        if (!autoConnectEnabled || internalApplyingProxy) {
                            lastKnownProxyEnabled = true;
                            return;
                        }

                        boolean wasEnabled = lastKnownProxyEnabled;
                        lastKnownProxyEnabled = true;

                        ProxySettings settings = (ProxySettings) param.args[1];

                        // Only auto-connect if no proxy was chosen or settings are invalid
                        boolean needsWorking = (settings == null || !settings.isValid());

                        if (needsWorking) {
                            if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
                                sBgPool.execute(new Runnable() {
                                    @Override
                                    public void run() {
                                        try {
                                            final ProxySettings working = findFirstAliveProxy(1500);
                                            if (working != null) {
                                                AndroidUtilities.runOnUIThread(new Runnable() {
                                                    @Override
                                                    public void run() {
                                                        applyProxySettings(working, true);
                                                    }
                                                });
                                            } else if (onAutoConnectFallback != null) {
                                                onAutoConnectFallback.run();
                                            }
                                        } catch (Throwable ignored) {}
                                    }
                                });
                            } else {
                                ProxySettings working = findFirstAliveProxy(1500);
                                if (working != null) {
                                    param.args[1] = working;
                                    applyProxySettings(working, false);
                                } else if (onAutoConnectFallback != null) {
                                    onAutoConnectFallback.run();
                                }
                            }
                        } else if (!wasEnabled) {
                            // Proxy was just toggled ON: monitor if selected proxy fails to connect
                            sBgPool.execute(new Runnable() {
                                @Override
                                public void run() {
                                    try {
                                        Thread.sleep(3500);
                                        if (!SharedConfig.isProxyEnabled()) return;
                                        int account = UserConfig.selectedAccount;
                                        int state = ConnectionsManager.getInstance(account).getConnectionState();
                                        if (state == ConnectionsManager.ConnectionStateConnectingToProxy ||
                                            state == ConnectionsManager.ConnectionStateConnecting) {
                                            ProxySettings working = findFirstAliveProxy(2200);
                                            if (working != null) {
                                                applyProxySettings(working, true);
                                            } else if (onAutoConnectFallback != null) {
                                                onAutoConnectFallback.run();
                                            }
                                        }
                                    } catch (Throwable ignored) {}
                                }
                            });
                        }
                    } catch (Throwable t) {
                        Log.e(TAG, "setProxySettings hook error", t);
                    }
                }
            });
            if (u != null) sHooks.add(u);
        } catch (Throwable t) {
            Log.e(TAG, "hook setProxySettings failed", t);
        }
        // ProxyListActivity hooks are managed from Python (BasePlugin.hook_method)
        hookLaunchActivityResult();
    }

    private static void hookLaunchActivityResult() {
        try {
            Method m = LaunchActivity.class.getDeclaredMethod("onActivityResult", int.class, int.class, Intent.class);
            m.setAccessible(true);
            XC_MethodHook.Unhook u = XposedBridge.hookMethod(m, new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    try {
                        int reqCode = (Integer) param.args[0];
                        if (reqCode == 98765) {
                            int resCode = (Integer) param.args[1];
                            Intent data = (Intent) param.args[2];
                            Activity act = (Activity) param.thisObject;
                            if (resCode == Activity.RESULT_OK && data != null && data.getData() != null && act != null) {
                                final Uri uri = data.getData();
                                final Context appCtx = act.getApplicationContext() != null ? act.getApplicationContext() : act;
                                final Runnable cb = onFilePickedCallback;
                                sBgPool.execute(new Runnable() {
                                    @Override
                                    public void run() {
                                        InputStream is = null;
                                        try {
                                            is = appCtx.getContentResolver().openInputStream(uri);
                                            if (is != null) {
                                                BufferedReader br = new BufferedReader(new InputStreamReader(is, "UTF-8"));
                                                StringBuilder sb = new StringBuilder();
                                                String line;
                                                while ((line = br.readLine()) != null) {
                                                    sb.append(line).append("\n");
                                                }
                                                br.close();
                                                lastPickedFileContent = sb.toString();
                                                if (cb != null) {
                                                    AndroidUtilities.runOnUIThread(new Runnable() {
                                                        @Override
                                                        public void run() {
                                                            try {
                                                                cb.run();
                                                            } catch (Throwable ignored) {}
                                                        }
                                                    });
                                                }
                                            }
                                        } catch (Throwable t) {
                                            Log.e(TAG, "read picked file error", t);
                                        } finally {
                                            if (is != null) {
                                                try { is.close(); } catch (Throwable ignored) {}
                                            }
                                        }
                                    }
                                });
                            }
                            param.setResult(null);
                        }
                    } catch (Throwable t) {
                        Log.e(TAG, "onActivityResult hook error", t);
                    }
                }
            });
            if (u != null) sHooks.add(u);
        } catch (Throwable t) {
            Log.e(TAG, "hookLaunchActivityResult failed", t);
        }
    }

    public static boolean pyOpenFilePicker(final Object ctxOrAct, final Runnable cb) {
        try {
            Activity act = null;
            if (ctxOrAct instanceof Activity) {
                act = (Activity) ctxOrAct;
            } else if (ctxOrAct instanceof android.content.ContextWrapper) {
                Context c = (Context) ctxOrAct;
                while (c instanceof android.content.ContextWrapper) {
                    if (c instanceof Activity) {
                        act = (Activity) c;
                        break;
                    }
                    c = ((android.content.ContextWrapper) c).getBaseContext();
                }
            }
            if (act == null) {
                act = LaunchActivity.instance;
            }
            if (act == null) return false;

            onFilePickedCallback = cb;
            lastPickedFileContent = "";
            Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
            intent.addCategory(Intent.CATEGORY_OPENABLE);
            intent.setType("*/*");
            try {
                intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"text/plain", "application/octet-stream", "*/*"});
            } catch (Throwable ignored) {}
            act.startActivityForResult(intent, 98765);
            return true;
        } catch (Throwable t) {
            Log.e(TAG, "pyOpenFilePicker error", t);
            return false;
        }
    }

    public static String pyGetLastPickedFileContent() {
        return lastPickedFileContent != null ? lastPickedFileContent : "";
    }

    public static void openProxyManagerSettings(BaseFragment fragment) {
        try {
            Class<?> controllerCls = Class.forName("com.exteragram.messenger.plugins.PluginsController");
            Method getInstance = controllerCls.getMethod("getInstance");
            Object controller = getInstance.invoke(null);
            Field pluginsField = null;
            try {
                pluginsField = controllerCls.getField("plugins");
            } catch (Throwable t) {
                pluginsField = controllerCls.getDeclaredField("plugins");
                pluginsField.setAccessible(true);
            }
            java.util.Map<?, ?> map = (java.util.Map<?, ?>) pluginsField.get(controller);
            Object javaPlugin = map != null ? map.get("proxy_manager") : null;
            if (javaPlugin != null) {
                Class<?> actCls = Class.forName("com.exteragram.messenger.plugins.ui.PluginSettingsActivity");
                Constructor<?>[] ctors = actCls.getConstructors();
                BaseFragment targetFragment = null;
                for (Constructor<?> c : ctors) {
                    if (c.getParameterTypes().length == 1) {
                        targetFragment = (BaseFragment) c.newInstance(javaPlugin);
                        break;
                    }
                }
                if (targetFragment != null && fragment != null) {
                    fragment.presentFragment(targetFragment);
                }
            }
        } catch (Throwable t) {
            Log.e(TAG, "openProxyManagerSettings error", t);
        }
    }

    public static synchronized void unload() {
        for (XC_MethodHook.Unhook u : sHooks) {
            try {
                if (u != null) u.unhook();
            } catch (Throwable ignored) {}
        }
        sHooks.clear();
        onQuickSearchProxy = null;
        onAutoConnectFallback = null;
        onFilePickedCallback = null;
        loaded = false;
        Log.d(TAG, "DEX module unloaded");
    }

    public static void pySetAutoConnect(boolean enabled) {
        autoConnectEnabled = enabled;
    }

    public static void pySetAutoConnectFallback(Runnable fallback) {
        onAutoConnectFallback = fallback;
    }

    public static long getOpenChatDialogId() {
        try {
            LaunchActivity la = LaunchActivity.instance;
            if (la == null || la.isFinishing()) return 0;

            // Check if PhotoViewer is currently open
            try {
                if (!sPhotoViewerInit) {
                    sPhotoViewerInit = true;
                    Class<?> pvClass = Class.forName("org.telegram.ui.PhotoViewer");
                    sPvGetInstanceM = pvClass.getMethod("getInstance");
                    sPvIsVisibleM = pvClass.getMethod("isVisible");
                    sPvGetCurMsgM = pvClass.getMethod("getCurrentMessageObject");
                }
                if (sPvGetInstanceM != null && sPvIsVisibleM != null && sPvGetCurMsgM != null) {
                    Object pv = sPvGetInstanceM.invoke(null);
                    if (pv != null && Boolean.TRUE.equals(sPvIsVisibleM.invoke(pv))) {
                        Object msg = sPvGetCurMsgM.invoke(pv);
                        if (msg instanceof MessageObject) {
                            return ((MessageObject) msg).getDialogId();
                        }
                    }
                }
            } catch (Throwable ignored) {}

            BaseFragment f = la.getActionBarLayout() != null ? la.getActionBarLayout().getLastFragment() : null;
            if (f != null && "ChatActivity".equals(f.getClass().getSimpleName())) {
                Method m = sChatGetDialogIdM;
                if (m == null || !m.getDeclaringClass().isInstance(f)) {
                    m = f.getClass().getMethod("getDialogId");
                    sChatGetDialogIdM = m;
                }
                return (Long) m.invoke(f);
            }
        } catch (Throwable ignored) {}
        return 0;
    }

    public interface ChannelPickerCallback {
        void onChannelsPicked(String jsonArrayStr);
    }

    public static void pyOpenChannelPicker(final Object hostFragment, final ChannelPickerCallback callback) {
        AndroidUtilities.runOnUIThread(new Runnable() {
            @Override
            public void run() {
                try {
                    BaseFragment currentFragment = null;
                    if (hostFragment instanceof BaseFragment) {
                        currentFragment = (BaseFragment) hostFragment;
                    }
                    if (currentFragment == null) {
                        LaunchActivity la = LaunchActivity.instance;
                        if (la != null && !la.isFinishing() && la.getActionBarLayout() != null) {
                            currentFragment = la.getActionBarLayout().getLastFragment();
                        }
                    }
                    if (currentFragment == null) return;

                    android.os.Bundle args = new android.os.Bundle();
                    args.putBoolean("onlySelect", true);
                    args.putBoolean("checkCanWrite", false);
                    args.putBoolean("canSelectTopics", true);
                    args.putInt("dialogsType", 3);
                    args.putBoolean("resetDelegate", true);
                    args.putBoolean("allowSwitchAccount", false);

                    Class<?> daClass = Class.forName("org.telegram.ui.DialogsActivity");
                    Constructor<?> ctor = daClass.getConstructor(android.os.Bundle.class);
                    final BaseFragment fragment = (BaseFragment) ctor.newInstance(args);

                    Class<?> delegateClass = Class.forName("org.telegram.ui.DialogsActivity$DialogsActivityDelegate");
                    Object proxy = java.lang.reflect.Proxy.newProxyInstance(delegateClass.getClassLoader(), new Class<?>[]{delegateClass}, new java.lang.reflect.InvocationHandler() {
                        @Override
                        public Object invoke(Object prx, Method method, Object[] mArgs) throws Throwable {
                            if ("didSelectDialogs".equals(method.getName())) {
                                try {
                                    if (mArgs != null && mArgs.length > 1 && mArgs[1] instanceof ArrayList) {
                                        ArrayList<?> list = (ArrayList<?>) mArgs[1];
                                        JSONArray arr = new JSONArray();
                                        for (Object item : list) {
                                            long did = 0;
                                            long tid = 0;
                                            if (item instanceof Number) {
                                                did = ((Number) item).longValue();
                                            } else if (item != null) {
                                                try {
                                                    Field f = item.getClass().getDeclaredField("dialogId");
                                                    f.setAccessible(true);
                                                    did = f.getLong(item);
                                                } catch (Throwable ignored) {
                                                    try {
                                                        Field f = item.getClass().getDeclaredField("id");
                                                        f.setAccessible(true);
                                                        did = f.getLong(item);
                                                    } catch (Throwable ignored2) {}
                                                }
                                                try {
                                                    Field f = item.getClass().getDeclaredField("topicId");
                                                    f.setAccessible(true);
                                                    tid = f.getLong(item);
                                                } catch (Throwable ignored) {}
                                            }
                                            if (did != 0) {
                                                JSONObject obj = new JSONObject();
                                                obj.put("did", did);
                                                obj.put("tid", tid);
                                                arr.put(obj);
                                            }
                                        }

                                        for (Object arg : mArgs) {
                                            if (arg instanceof BaseFragment) {
                                                try {
                                                    ((BaseFragment) arg).finishFragment();
                                                } catch (Throwable ignored) {}
                                            }
                                        }
                                        try {
                                            fragment.finishFragment();
                                        } catch (Throwable ignored) {}

                                        if (callback != null && arr.length() > 0) {
                                            final String json = arr.toString();
                                            AndroidUtilities.runOnUIThread(new Runnable() {
                                                @Override
                                                public void run() {
                                                    callback.onChannelsPicked(json);
                                                }
                                            });
                                        }
                                    }
                                } catch (Throwable t) {
                                    Log.e(TAG, "didSelectDialogs error", t);
                                }
                                return true;
                            }
                            return null;
                        }
                    });

                    Method setDelegate = daClass.getMethod("setDelegate", delegateClass);
                    setDelegate.invoke(fragment, proxy);
                    currentFragment.presentFragment(fragment);
                } catch (Throwable t) {
                    Log.e(TAG, "pyOpenChannelPicker error", t);
                }
            }
        });
    }

    public static String pyGetMediaTransferSnapshot() {
        try {
            int account = UserConfig.selectedAccount;
            FileLoader fl = FileLoader.getInstance(account);
            long openDialogId = getOpenChatDialogId();

            if (!sFileLoaderInit) {
                sFileLoaderInit = true;
                try {
                    Field f = FileLoader.class.getDeclaredField("loadOperationPaths");
                    f.setAccessible(true);
                    sFlLoadOpPathsF = f;
                } catch (Throwable ignored) {}
                try {
                    Field f = FileLoader.class.getDeclaredField("uploadOperationPaths");
                    f.setAccessible(true);
                    sFlUploadOpPathsF = f;
                } catch (Throwable ignored) {}
                try {
                    Field f = FileLoader.class.getDeclaredField("uploadOperationPathsEnc");
                    f.setAccessible(true);
                    sFlUploadOpPathsEncF = f;
                } catch (Throwable ignored) {}
            }

            StringBuilder sb = new StringBuilder();

            // 1. Incoming downloads strictly belonging to the currently open chat/channel
            if (openDialogId != 0 && sFlLoadOpPathsF != null) {
                try {
                    ConcurrentHashMap<?, ?> map = (ConcurrentHashMap<?, ?>) sFlLoadOpPathsF.get(fl);
                    if (map != null && !map.isEmpty()) {
                        for (Object op : map.values()) {
                            if (op == null) continue;
                            if (!sLoadOpInit) {
                                sLoadOpInit = true;
                                Class<?> opClass = op.getClass();
                                try { Field f = opClass.getDeclaredField("state"); f.setAccessible(true); sLoadOpStateF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("paused"); f.setAccessible(true); sLoadOpPausedF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("parentObject"); f.setAccessible(true); sLoadOpParentF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("downloadedBytes"); f.setAccessible(true); sLoadOpBytesF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("totalBytesCount"); f.setAccessible(true); sLoadOpTotalF = f; } catch (Throwable ignored) {}
                            }

                            if (sLoadOpStateF != null && sLoadOpStateF.getInt(op) != 1) continue;
                            if (sLoadOpPausedF != null && sLoadOpPausedF.getBoolean(op)) continue;

                            // Skip ops without a concrete chat parent (avatars, stickers, previews, preloads).
                            if (sLoadOpParentF == null) continue;
                            Object parent = sLoadOpParentF.get(op);
                            if (parent == null) continue;
                            long opDialogId = 0;
                            if (parent instanceof MessageObject) {
                                opDialogId = ((MessageObject) parent).getDialogId();
                            } else {
                                try {
                                    Method getDidM = parent.getClass().getMethod("getDialogId");
                                    opDialogId = (Long) getDidM.invoke(parent);
                                } catch (Throwable ignored) {}
                            }
                            if (opDialogId == 0 || opDialogId != openDialogId) continue;

                            long dl = (sLoadOpBytesF != null) ? sLoadOpBytesF.getLong(op) : 0;
                            long tot = (sLoadOpTotalF != null) ? sLoadOpTotalF.getLong(op) : 0;
                            if (tot > 0 && dl >= tot) continue; // already finished downloading

                            if (sb.length() > 0) sb.append(',');
                            sb.append('d').append(System.identityHashCode(op)).append(':').append(dl);
                        }
                    }
                } catch (Throwable ignored) {}
            }

            // 2. Outgoing uploads strictly in progress
            try {
                Field[] uploadFields = new Field[]{sFlUploadOpPathsF, sFlUploadOpPathsEncF};
                for (Field f : uploadFields) {
                    if (f == null) continue;
                    try {
                        ConcurrentHashMap<?, ?> map = (ConcurrentHashMap<?, ?>) f.get(fl);
                        if (map == null || map.isEmpty()) continue;
                        for (Object op : map.values()) {
                            if (op == null) continue;
                            if (!sUploadOpInit) {
                                sUploadOpInit = true;
                                Class<?> opClass = op.getClass();
                                try { Field uf = opClass.getDeclaredField("started"); uf.setAccessible(true); sUploadOpStartedF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("state"); uf.setAccessible(true); sUploadOpStateF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("totalFileSize"); uf.setAccessible(true); sUploadOpTotalF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("uploadedBytesCount"); uf.setAccessible(true); sUploadOpBytesF = uf; } catch (Throwable ignored) {}
                            }
                            if (sUploadOpStartedF != null && !sUploadOpStartedF.getBoolean(op)) continue;
                            if (sUploadOpStateF != null && sUploadOpStateF.getInt(op) != 1) continue;
                            long total = (sUploadOpTotalF != null) ? sUploadOpTotalF.getLong(op) : 0;
                            long uploaded = (sUploadOpBytesF != null) ? sUploadOpBytesF.getLong(op) : 0;
                            if (total > 0 && uploaded >= total) continue;

                            if (sb.length() > 0) sb.append(',');
                            sb.append('u').append(System.identityHashCode(op)).append(':').append(uploaded);
                        }
                    } catch (Throwable ignored) {}
                }
            } catch (Throwable ignored) {}

            return sb.toString();
        } catch (Throwable t) {
            return "";
        }
    }

    public static long pyGetMediaTransferBytes() {
        try {
            int account = UserConfig.selectedAccount;
            FileLoader fl = FileLoader.getInstance(account);
            long openDialogId = getOpenChatDialogId();

            if (!sFileLoaderInit) {
                sFileLoaderInit = true;
                try {
                    Field f = FileLoader.class.getDeclaredField("loadOperationPaths");
                    f.setAccessible(true);
                    sFlLoadOpPathsF = f;
                } catch (Throwable ignored) {}
                try {
                    Field f = FileLoader.class.getDeclaredField("uploadOperationPaths");
                    f.setAccessible(true);
                    sFlUploadOpPathsF = f;
                } catch (Throwable ignored) {}
                try {
                    Field f = FileLoader.class.getDeclaredField("uploadOperationPathsEnc");
                    f.setAccessible(true);
                    sFlUploadOpPathsEncF = f;
                } catch (Throwable ignored) {}
            }

            long sum = 0;
            int activeCount = 0;

            // 1. Check incoming downloads (in open chat / channel)
            if (openDialogId != 0 && sFlLoadOpPathsF != null) {
                try {
                    ConcurrentHashMap<?, ?> map = (ConcurrentHashMap<?, ?>) sFlLoadOpPathsF.get(fl);
                    if (map != null && !map.isEmpty()) {
                        for (Object op : map.values()) {
                            if (op == null) continue;
                            if (!sLoadOpInit) {
                                sLoadOpInit = true;
                                Class<?> opClass = op.getClass();
                                try { Field f = opClass.getDeclaredField("state"); f.setAccessible(true); sLoadOpStateF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("paused"); f.setAccessible(true); sLoadOpPausedF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("parentObject"); f.setAccessible(true); sLoadOpParentF = f; } catch (Throwable ignored) {}
                                try { Field f = opClass.getDeclaredField("downloadedBytes"); f.setAccessible(true); sLoadOpBytesF = f; } catch (Throwable ignored) {}
                            }

                            if (sLoadOpStateF != null) {
                                int state = sLoadOpStateF.getInt(op);
                                // 1 is stateDownloading
                                if (state != 1) {
                                    continue;
                                }
                            }

                            if (sLoadOpPausedF != null && sLoadOpPausedF.getBoolean(op)) {
                                continue;
                            }

                            if (sLoadOpParentF != null) {
                                Object parent = sLoadOpParentF.get(op);
                                if (parent != null) {
                                    long opDialogId = 0;
                                    if (parent instanceof MessageObject) {
                                        opDialogId = ((MessageObject) parent).getDialogId();
                                    } else {
                                        try {
                                            Method getDidM = parent.getClass().getMethod("getDialogId");
                                            opDialogId = (Long) getDidM.invoke(parent);
                                        } catch (Throwable ignored) {}
                                    }
                                    if (opDialogId != 0 && opDialogId != openDialogId) {
                                        // Belongs to background chat, not the open one
                                        continue;
                                    }
                                }
                            }

                            if (sLoadOpBytesF != null) {
                                sum += sLoadOpBytesF.getLong(op);
                                activeCount++;
                            }
                        }
                    }
                } catch (Throwable ignored) {}
            }

            // 2. Check outgoing uploads (media uploading to be sent: photos, videos, files, voice notes)
            try {
                Field[] uploadFields = new Field[]{sFlUploadOpPathsF, sFlUploadOpPathsEncF};
                for (Field f : uploadFields) {
                    if (f == null) continue;
                    try {
                        ConcurrentHashMap<?, ?> map = (ConcurrentHashMap<?, ?>) f.get(fl);
                        if (map == null || map.isEmpty()) continue;

                        for (Object op : map.values()) {
                            if (op == null) continue;
                            if (!sUploadOpInit) {
                                sUploadOpInit = true;
                                Class<?> opClass = op.getClass();
                                try { Field uf = opClass.getDeclaredField("started"); uf.setAccessible(true); sUploadOpStartedF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("state"); uf.setAccessible(true); sUploadOpStateF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("totalFileSize"); uf.setAccessible(true); sUploadOpTotalF = uf; } catch (Throwable ignored) {}
                                try { Field uf = opClass.getDeclaredField("uploadedBytesCount"); uf.setAccessible(true); sUploadOpBytesF = uf; } catch (Throwable ignored) {}
                            }

                            if (sUploadOpStartedF != null && !sUploadOpStartedF.getBoolean(op)) {
                                continue;
                            }

                            if (sUploadOpStateF != null) {
                                int state = sUploadOpStateF.getInt(op);
                                // state 1 is active upload; state 2 is canceled
                                if (state != 1) continue;
                            }

                            long total = (sUploadOpTotalF != null) ? sUploadOpTotalF.getLong(op) : 0;
                            long uploaded = (sUploadOpBytesF != null) ? sUploadOpBytesF.getLong(op) : 0;

                            if (total > 0 && uploaded >= total) {
                                continue; // upload already finished
                            }

                            sum += uploaded;
                            activeCount++;
                        }
                    } catch (Throwable ignored) {}
                }
            } catch (Throwable ignored) {}

            if (activeCount == 0) {
                return -1;
            }
            return sum;
        } catch (Throwable t) {
            return -1;
        }
    }

    public static long pyGetDownloadingBytes() {
        return pyGetMediaTransferBytes();
    }

    public static boolean pySwitchToNextProxy(final String cooldownJson, final int strategy, final String smartScoresJson) {
        try {
            ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.size() <= 1) return false;

            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            Field settingsF = piClass.getField("settings");
            Field availF = piClass.getField("available");
            Field availTimeF = piClass.getField("availableCheckTime");
            Field pingF = null;
            try { pingF = piClass.getField("ping"); } catch (Throwable ignored) {}

            Method curM = ProxyController.class.getMethod("getCurrentProxy");
            Object curPi = null;
            try { curPi = curM.invoke(pc); } catch (Throwable ignored) {}

            int curIndex = -1;
            if (curPi != null) {
                for (int i = 0; i < list.size(); i++) {
                    if (list.get(i) == curPi) {
                        curIndex = i;
                        break;
                    }
                }
            }

            java.util.HashSet<String> cooldownKeys = new java.util.HashSet<String>();
            if (cooldownJson != null && !cooldownJson.trim().isEmpty()) {
                try {
                    JSONArray arr = new JSONArray(cooldownJson);
                    for (int k = 0; k < arr.length(); k++) {
                        String s = arr.optString(k, "").trim().toLowerCase();
                        if (!s.isEmpty()) cooldownKeys.add(s);
                    }
                } catch (Throwable ignored) {}
            }

            JSONObject smartScores = null;
            if (smartScoresJson != null && !smartScoresJson.trim().isEmpty()) {
                try {
                    smartScores = new JSONObject(smartScoresJson);
                } catch (Throwable ignored) {}
            }

            ArrayList<Integer> candidates = new ArrayList<Integer>();
            for (int step = 1; step < list.size(); step++) {
                int nextIndex = (curIndex + step) % list.size();
                Object pi = list.get(nextIndex);
                if (pi == null || pi == curPi) continue;
                try {
                    ProxySettings ps = (ProxySettings) settingsF.get(pi);
                    if (ps == null || !ps.isValid()) continue;

                    String k1 = (ps.getAddress() + ":" + ps.getPort()).toLowerCase();
                    String k2 = ps.getAddress().toLowerCase();
                    if (cooldownKeys.contains(k1) || cooldownKeys.contains(k2)) continue;

                    long avTime = availTimeF.getLong(pi);
                    boolean av = availF.getBoolean(pi);
                    if (avTime > 0 && !av) continue;

                    candidates.add(nextIndex);
                } catch (Throwable ignored) {}
            }

            if (candidates.isEmpty()) {
                for (int step = 1; step < list.size(); step++) {
                    int nextIndex = (curIndex + step) % list.size();
                    Object pi = list.get(nextIndex);
                    if (pi == null || pi == curPi) continue;
                    try {
                        ProxySettings ps = (ProxySettings) settingsF.get(pi);
                        if (ps != null && ps.isValid()) candidates.add(nextIndex);
                    } catch (Throwable ignored) {}
                }
            }

            if (candidates.isEmpty()) return false;

            // Rank candidates according to strategy, then verify liveness off UI thread
            ArrayList<Integer> rankedIndices = new ArrayList<Integer>(candidates);
            if (strategy == 1) { // Random / Weighted random
                java.util.Collections.shuffle(rankedIndices);
                if (smartScores != null && smartScores.length() > 0) {
                    final JSONObject scoresRef = smartScores;
                    Collections.sort(rankedIndices, new Comparator<Integer>() {
                        @Override
                        public int compare(Integer iA, Integer iB) {
                            double scA = 1.0, scB = 1.0;
                            try {
                                ProxySettings pA = (ProxySettings) settingsF.get(list.get(iA));
                                if (pA != null) {
                                    scA = scoresRef.optDouble((pA.getAddress() + ":" + pA.getPort()).toLowerCase(),
                                            scoresRef.optDouble(pA.getAddress().toLowerCase(), 1.0));
                                }
                            } catch (Throwable ignored) {}
                            try {
                                ProxySettings pB = (ProxySettings) settingsF.get(list.get(iB));
                                if (pB != null) {
                                    scB = scoresRef.optDouble((pB.getAddress() + ":" + pB.getPort()).toLowerCase(),
                                            scoresRef.optDouble(pB.getAddress().toLowerCase(), 1.0));
                                }
                            } catch (Throwable ignored) {}
                            return Double.compare(scB, scA);
                        }
                    });
                }
            } else if (strategy == 0) { // Lowest ping weighted by smart score
                final JSONObject scoresRef = smartScores;
                final Field fPing = pingF;
                Collections.sort(rankedIndices, new Comparator<Integer>() {
                    @Override
                    public int compare(Integer iA, Integer iB) {
                        double eA = Double.MAX_VALUE, eB = Double.MAX_VALUE;
                        try {
                            Object piA = list.get(iA);
                            long rp = (fPing != null) ? fPing.getLong(piA) : 0L;
                            double bp = (rp > 0) ? (double) rp : 400.0;
                            double sc = 1.0;
                            if (scoresRef != null && scoresRef.length() > 0) {
                                ProxySettings ps = (ProxySettings) settingsF.get(piA);
                                if (ps != null) {
                                    sc = scoresRef.optDouble((ps.getAddress() + ":" + ps.getPort()).toLowerCase(),
                                            scoresRef.optDouble(ps.getAddress().toLowerCase(), 1.0));
                                }
                            }
                            if (sc <= 0.05) sc = 0.05;
                            eA = bp / sc;
                        } catch (Throwable ignored) {}
                        try {
                            Object piB = list.get(iB);
                            long rp = (fPing != null) ? fPing.getLong(piB) : 0L;
                            double bp = (rp > 0) ? (double) rp : 400.0;
                            double sc = 1.0;
                            if (scoresRef != null && scoresRef.length() > 0) {
                                ProxySettings ps = (ProxySettings) settingsF.get(piB);
                                if (ps != null) {
                                    sc = scoresRef.optDouble((ps.getAddress() + ":" + ps.getPort()).toLowerCase(),
                                            scoresRef.optDouble(ps.getAddress().toLowerCase(), 1.0));
                                }
                            }
                            if (sc <= 0.05) sc = 0.05;
                            eB = bp / sc;
                        } catch (Throwable ignored) {}
                        return Double.compare(eA, eB);
                    }
                });
            }

            int chosenIndex = -1;
            int verifiedPing = -1;
            if (android.os.Looper.myLooper() != android.os.Looper.getMainLooper()) {
                int toProbe = Math.min(rankedIndices.size(), 10);
                for (int i = 0; i < toProbe; i++) {
                    int idx = rankedIndices.get(i);
                    Object candPi = list.get(idx);
                    try {
                        ProxySettings cps = (ProxySettings) settingsF.get(candPi);
                        if (cps == null || !cps.isValid()) continue;
                        String t = cps.getType() == ProxySettings.Type.WEB ? "WebProxy" : (cps.getType() == ProxySettings.Type.SOCKS5 ? "SOCKS5" : "MTProto");
                        int port = cps.getPort() > 0 ? cps.getPort() : 443;
                        if (pyCheckProxy(t, cps.getAddress(), port, 1800) < 0) continue;
                        int rp = checkProxyReal(cps, 2500);
                        if (rp >= 0) {
                            chosenIndex = idx;
                            verifiedPing = rp;
                            break;
                        }
                    } catch (Throwable ignored) {}
                }
            } else {
                chosenIndex = rankedIndices.get(0);
            }

            if (chosenIndex == -1) return false;

            final Object nextPi = list.get(chosenIndex);
            if (verifiedPing >= 0) {
                try {
                    availF.setBoolean(nextPi, true);
                    availTimeF.setLong(nextPi, SystemClock.elapsedRealtime());
                    if (pingF != null) pingF.setLong(nextPi, verifiedPing);
                } catch (Throwable ignored) {}
            }
            try {
                ProxySettings ps = (ProxySettings) settingsF.get(nextPi);
                if (ps != null) {
                    applyProxySettings(ps, true);
                }
            } catch (Throwable ignored) {}
            return true;
        } catch (Throwable t) {
            Log.e(TAG, "pySwitchToNextProxy error", t);
            return false;
        }
    }

    public static boolean pySwitchToNextProxy(final String cooldownJson, final int strategy) {
        return pySwitchToNextProxy(cooldownJson, strategy, null);
    }

    public static boolean pySwitchToNextProxy() {
        return pySwitchToNextProxy(null, 0, null);
    }

    private static void runOnUiSync(final Runnable action, long timeoutMs) {
        if (action == null) return;
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            action.run();
            return;
        }
        final CountDownLatch latch = new CountDownLatch(1);
        AndroidUtilities.runOnUIThread(new Runnable() {
            @Override
            public void run() {
                try {
                    action.run();
                } catch (Throwable t) {
                    Log.e(TAG, "runOnUiSync error", t);
                } finally {
                    latch.countDown();
                }
            }
        });
        try {
            latch.await(timeoutMs, TimeUnit.MILLISECONDS);
        } catch (Throwable ignored) {}
    }

    private static void postProxySettingsChangedOnUi() {
        AndroidUtilities.runOnUIThread(new Runnable() {
            @Override
            public void run() {
                try {
                    NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                } catch (Throwable ignored) {}
            }
        });
    }

    private static boolean isHexString(String s) {
        if (s == null || s.isEmpty()) return false;
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            boolean hex = (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
            if (!hex) return false;
        }
        return true;
    }

    private static String normalizeSecretForKey(ProxySettings ps) {
        if (ps == null) return "";
        String sec = ps.getSecret();
        if (sec == null) return "";
        if (ps.getType() == ProxySettings.Type.WEB || isHexString(sec)) {
            return sec.toLowerCase(Locale.US);
        }
        return sec;
    }

    private static String buildSettingsDedupKey(ProxySettings ps) {
        if (ps == null || ps.getAddress() == null) return "";
        String typeTag = ps.getType() != null ? ps.getType().name() : "MTPROTO";
        String addr = ps.getAddress().trim().toLowerCase(Locale.US);
        if (ps.getType() == ProxySettings.Type.WEB) {
            return typeTag + "|" + addr + "|" + normalizeSecretForKey(ps);
        }
        return typeTag + "|" + addr + ":" + ps.getPort() + "|" + normalizeSecretForKey(ps) + "|" + ps.getUser() + ":" + ps.getPassword();
    }

    private static Object findExistingProxyInfo(ProxyController pc, ProxySettings target) {
        if (pc == null || target == null) return null;
        try {
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.isEmpty()) return null;
            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            Field settingsF = piClass.getField("settings");
            String targetKey = buildSettingsDedupKey(target);
            for (int i = 0; i < list.size(); i++) {
                Object pi = list.get(i);
                if (pi == null) continue;
                ProxySettings eps = (ProxySettings) settingsF.get(pi);
                if (eps == null) continue;
                if (target.equals(eps) || (!targetKey.isEmpty() && targetKey.equals(buildSettingsDedupKey(eps)))) {
                    return pi;
                }
            }
        } catch (Throwable ignored) {}
        return null;
    }

    public static int pyEnforceProxyLimit(final int maxCount, final int policy, final String recentlyAddedJson) {
        if (maxCount <= 0) return 0;
        try {
            final ProxyController pc = ProxyController.getInstance();
            ArrayList<?> initList = pc.getProxyList();
            if (initList == null || initList.size() <= maxCount) return 0;

            final Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            final Field settingsF = piClass.getField("settings");
            final Field availF = piClass.getField("available");
            final Field availTimeF = piClass.getField("availableCheckTime");
            Field pf = null;
            try { pf = piClass.getField("ping"); } catch (Throwable ignored) {}
            final Field pingF = pf;

            final java.util.HashSet<String> protectedKeys = new java.util.HashSet<String>();
            if (recentlyAddedJson != null && !recentlyAddedJson.trim().isEmpty()) {
                try {
                    JSONArray arr = new JSONArray(recentlyAddedJson);
                    for (int k = 0; k < arr.length(); k++) {
                        String s = arr.optString(k, "").trim().toLowerCase();
                        if (!s.isEmpty()) protectedKeys.add(s);
                    }
                } catch (Throwable ignored) {}
            }

            final int[] deletedBox = new int[]{0};
            runOnUiSync(new Runnable() {
                @Override
                public void run() {
                    try {
                        ArrayList<?> list = pc.getProxyList();
                        if (list == null || list.size() <= maxCount) return;

                        Method delM = ProxyController.class.getMethod("deleteProxy", piClass);
                        Method curM = ProxyController.class.getMethod("getCurrentProxy");
                        Object curPi = null;
                        try { curPi = curM.invoke(pc); } catch (Throwable ignored) {}

                        int deleted = 0;
                        int remaining = list.size();

                        // Pass 1: remove dead proxies first (skipping current & protected)
                        for (int i = list.size() - 1; i >= 0 && remaining > maxCount; i--) {
                            Object pi = list.get(i);
                            if (pi == null || pi == curPi) continue;
                            try {
                                ProxySettings ps = (ProxySettings) settingsF.get(pi);
                                if (ps != null) {
                                    String k1 = (ps.getAddress() + ":" + ps.getPort()).toLowerCase();
                                    String k2 = ps.getAddress().toLowerCase();
                                    if (protectedKeys.contains(k1) || protectedKeys.contains(k2)) continue;
                                }
                                long avTime = availTimeF.getLong(pi);
                                boolean av = availF.getBoolean(pi);
                                if (avTime > 0 && !av) {
                                    delM.invoke(pc, pi);
                                    deleted++;
                                    remaining--;
                                }
                            } catch (Throwable ignored) {}
                        }

                        // Pass 2: remove non-protected proxies (oldest/slowest) until remaining <= maxCount
                        if (remaining > maxCount) {
                            ArrayList<?> currentList = pc.getProxyList();
                            if (currentList != null) {
                                ArrayList<Object> sorted = new ArrayList<Object>(currentList);
                                Collections.sort(sorted, new Comparator<Object>() {
                                    @Override
                                    public int compare(Object a, Object b) {
                                        long pA = Long.MAX_VALUE, pB = Long.MAX_VALUE;
                                        try {
                                            boolean avA = availF.getBoolean(a);
                                            long pingA = (pingF != null) ? pingF.getLong(a) : 0L;
                                            pA = avA ? (pingA > 0 ? pingA : 99999L) : Long.MAX_VALUE;
                                        } catch (Throwable ignored) {}
                                        try {
                                            boolean avB = availF.getBoolean(b);
                                            long pingB = (pingF != null) ? pingF.getLong(b) : 0L;
                                            pB = avB ? (pingB > 0 ? pingB : 99999L) : Long.MAX_VALUE;
                                        } catch (Throwable ignored) {}
                                        return Long.compare(pB, pA);
                                    }
                                });

                                for (Object pi : sorted) {
                                    if (remaining <= maxCount) break;
                                    if (pi == null || pi == curPi) continue;
                                    try {
                                        ProxySettings ps = (ProxySettings) settingsF.get(pi);
                                        if (ps != null) {
                                            String k1 = (ps.getAddress() + ":" + ps.getPort()).toLowerCase();
                                            String k2 = ps.getAddress().toLowerCase();
                                            if (protectedKeys.contains(k1) || protectedKeys.contains(k2)) continue;
                                        }
                                        delM.invoke(pc, pi);
                                        deleted++;
                                        remaining--;
                                    } catch (Throwable ignored) {}
                                }
                            }
                        }

                        // Pass 3: strict enforcement - never exceed maxCount even if all are recently added
                        if (remaining > maxCount) {
                            ArrayList<?> currentList = pc.getProxyList();
                            if (currentList != null) {
                                for (int i = currentList.size() - 1; i >= 0 && remaining > maxCount; i--) {
                                    Object pi = currentList.get(i);
                                    if (pi == null || pi == curPi) continue;
                                    try {
                                        delM.invoke(pc, pi);
                                        deleted++;
                                        remaining--;
                                    } catch (Throwable ignored) {}
                                }
                            }
                        }

                        if (deleted > 0) {
                            try {
                                Method syncM = ProxyController.class.getDeclaredMethod("syncProxyList");
                                syncM.setAccessible(true);
                                syncM.invoke(pc);
                            } catch (Throwable ignored) {}
                            pc.saveProxyList();
                            try {
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                            } catch (Throwable ignored) {}
                        }
                        deletedBox[0] = deleted;
                    } catch (Throwable t) {
                        Log.e(TAG, "pyEnforceProxyLimit UI error", t);
                    }
                }
            }, 10000L);
            return deletedBox[0];
        } catch (Throwable t) {
            Log.e(TAG, "pyEnforceProxyLimit error", t);
            return 0;
        }
    }

    private static ProxySettings findFirstAliveProxy(int timeoutMs) {
        try {
            // Never run blocking socket/network checks on UI thread
            if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
                return null;
            }
            ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.isEmpty()) return null;
            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            Field settingsF = piClass.getField("settings");
            Field availF = piClass.getField("available");
            Field availTimeF = piClass.getField("availableCheckTime");

            long nowElapsed = SystemClock.elapsedRealtime();
            final ArrayList<ProxySettings> preferred = new ArrayList<ProxySettings>();
            final ArrayList<ProxySettings> unchecked = new ArrayList<ProxySettings>();
            final ArrayList<ProxySettings> staleFailed = new ArrayList<ProxySettings>();
            for (int i = 0; i < list.size(); i++) {
                Object pi = list.get(i);
                if (pi == null) continue;
                ProxySettings ps = (ProxySettings) settingsF.get(pi);
                if (ps == null || !ps.isValid()) continue;
                try {
                    boolean av = availF.getBoolean(pi);
                    long avTime = availTimeF.getLong(pi);
                    if (av && avTime > 0) {
                        preferred.add(ps);
                    } else if (!av && avTime > 0 && (nowElapsed - avTime < 30000L)) {
                        staleFailed.add(ps);
                    } else {
                        unchecked.add(ps);
                    }
                } catch (Throwable ignored) {
                    unchecked.add(ps);
                }
            }
            final ArrayList<ProxySettings> candidates = new ArrayList<ProxySettings>();
            candidates.addAll(preferred);
            candidates.addAll(unchecked);
            if (candidates.isEmpty()) {
                candidates.addAll(staleFailed);
            }
            if (candidates.isEmpty()) return null;

            final int effTimeout = Math.max(1500, timeoutMs);
            CompletionService<ProxySettings> tcpCs = new ExecutorCompletionService<ProxySettings>(sTcpPool);
            List<Future<ProxySettings>> tcpFutures = new ArrayList<Future<ProxySettings>>(candidates.size());
            final java.util.concurrent.atomic.AtomicBoolean foundWinner = new java.util.concurrent.atomic.AtomicBoolean(false);
            for (final ProxySettings ps : candidates) {
                tcpFutures.add(tcpCs.submit(new Callable<ProxySettings>() {
                    @Override
                    public ProxySettings call() {
                        if (foundWinner.get()) return null;
                        String t = ps.getType() == ProxySettings.Type.WEB ? "WebProxy" : (ps.getType() == ProxySettings.Type.SOCKS5 ? "SOCKS5" : "MTProto");
                        int port = ps.getPort() > 0 ? ps.getPort() : 443;
                        int tcpPing = pyCheckProxy(t, ps.getAddress(), port, Math.min(effTimeout, 2000));
                        return tcpPing >= 0 ? ps : null;
                    }
                }));
            }

            CompletionService<ProxySettings> realCs = new ExecutorCompletionService<ProxySettings>(sRealPool);
            List<Future<ProxySettings>> realFutures = new ArrayList<Future<ProxySettings>>();
            int submittedReal = 0;
            ProxySettings winner = null;

            try {
                for (int i = 0; i < candidates.size(); i++) {
                    if (foundWinner.get()) break;
                    try {
                        Future<ProxySettings> tf = tcpCs.take();
                        final ProxySettings ps = tf.get();
                        if (ps != null) {
                            submittedReal++;
                            realFutures.add(realCs.submit(new Callable<ProxySettings>() {
                                @Override
                                public ProxySettings call() {
                                    if (foundWinner.get()) return null;
                                    int rp = checkProxyReal(ps, effTimeout);
                                    if (rp >= 0) {
                                        foundWinner.set(true);
                                        return ps;
                                    }
                                    return null;
                                }
                            }));
                            Future<ProxySettings> ready;
                            while ((ready = realCs.poll()) != null) {
                                ProxySettings r = ready.get();
                                if (r != null) {
                                    winner = r;
                                    break;
                                }
                                submittedReal--;
                            }
                            if (winner != null) break;
                        }
                    } catch (Throwable ignored) {}
                }
                while (winner == null && submittedReal > 0) {
                    try {
                        Future<ProxySettings> rf = realCs.take();
                        submittedReal--;
                        ProxySettings r = rf.get();
                        if (r != null) {
                            winner = r;
                            break;
                        }
                    } catch (Throwable ignored) {
                        submittedReal--;
                    }
                }
            } finally {
                foundWinner.set(true);
                for (Future<ProxySettings> f : tcpFutures) {
                    try { if (!f.isDone()) f.cancel(true); } catch (Throwable ignored) {}
                }
                for (Future<ProxySettings> f : realFutures) {
                    try { if (!f.isDone()) f.cancel(true); } catch (Throwable ignored) {}
                }
            }
            return winner;
        } catch (Throwable t) {
            Log.e(TAG, "findFirstAliveProxy error", t);
        }
        return null;
    }

    private static void applyProxySettings(ProxySettings settings) {
        applyProxySettings(settings, true);
    }

    private static void applyProxySettings(final ProxySettings settings, final boolean notifyConnectionsManager) {
        try {
            if (settings == null || !settings.isValid()) return;
            runOnUiSync(new Runnable() {
                @Override
                public void run() {
                    try {
                        ProxyController pc = ProxyController.getInstance();
                        Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                        Object proxyInfo = findExistingProxyInfo(pc, settings);
                        if (proxyInfo == null) {
                            Constructor<?> ctor = piClass.getConstructor(ProxySettings.class);
                            proxyInfo = ctor.newInstance(settings);
                            try {
                                Method addM = ProxyController.class.getMethod("addProxy", piClass);
                                Object added = addM.invoke(pc, proxyInfo);
                                if (added != null) {
                                    proxyInfo = added;
                                }
                            } catch (Throwable ignored) {}
                        }
                        Method setCurM = ProxyController.class.getMethod("setCurrentProxy", piClass);
                        setCurM.invoke(pc, proxyInfo);
                        pc.saveProxyList();
                        try {
                            android.content.SharedPreferences.Editor editor = org.telegram.messenger.MessagesController.getGlobalMainSettings().edit();
                            editor.putBoolean("proxy_enabled", true);
                            settings.toSharedPreferences(editor);
                            editor.apply();
                        } catch (Throwable ignored) {}
                        lastKnownProxyEnabled = true;
                        if (notifyConnectionsManager) {
                            internalApplyingProxy = true;
                            try {
                                ConnectionsManager.setProxySettings(true, settings);
                            } catch (Throwable ignored) {
                            } finally {
                                internalApplyingProxy = false;
                            }
                        }
                        try {
                            NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                        } catch (Throwable ignored) {}
                    } catch (Throwable t) {
                        Log.e(TAG, "applyProxySettings UI error", t);
                    }
                }
            }, 8000L);
        } catch (Throwable t) {
            Log.e(TAG, "applyProxySettings error", t);
        }
    }

    public static boolean pyAddProxy(String link) {
        try {
            final ProxySettings settings = parseProxySettingsFromLink(link);
            if (settings != null && settings.isValid()) {
                final boolean[] okBox = new boolean[]{false};
                runOnUiSync(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            ProxyController pc = ProxyController.getInstance();
                            if (findExistingProxyInfo(pc, settings) != null) {
                                okBox[0] = true;
                                return;
                            }
                            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                            Constructor<?> ctor = piClass.getConstructor(ProxySettings.class);
                            Object proxyInfo = ctor.newInstance(settings);
                            Method addM = ProxyController.class.getMethod("addProxy", piClass);
                            addM.invoke(pc, proxyInfo);
                            pc.saveProxyList();
                            try {
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                            } catch (Throwable ignored) {}
                            okBox[0] = true;
                        } catch (Throwable t) {
                            Log.e(TAG, "pyAddProxy UI error", t);
                        }
                    }
                }, 8000L);
                return okBox[0];
            }
        } catch (Throwable t) {
            Log.e(TAG, "pyAddProxy error", t);
        }
        return false;
    }

    private static String[] extractHostAndPort(String link) {
        if (link == null || link.trim().isEmpty()) return null;
        String raw = link.trim();
        String tAddr = null;
        int tPort = 0;

        try {
            if (raw.startsWith("http://") || raw.startsWith("https://") || raw.startsWith("tg://")) {
                Uri uri = Uri.parse(raw);
                ProxySettings target = ProxySettings.fromUri(uri);
                if (target != null && target.isValid()) {
                    tAddr = target.getAddress();
                    tPort = target.getPort();
                }
            }
        } catch (Throwable ignored) {}

        if (tAddr == null || tAddr.isEmpty()) {
            int qIdx = raw.indexOf('?');
            if (qIdx >= 0) {
                String query = raw.substring(qIdx + 1);
                String[] pairs = query.split("&");
                for (String p : pairs) {
                    int eq = p.indexOf('=');
                    if (eq > 0) {
                        String k = p.substring(0, eq).trim();
                        String v = p.substring(eq + 1).trim();
                        if ("server".equalsIgnoreCase(k) || "host".equalsIgnoreCase(k)) {
                            try { tAddr = Uri.decode(v); } catch (Throwable ignored) { tAddr = v; }
                        } else if ("port".equalsIgnoreCase(k)) {
                            try { tPort = Integer.parseInt(v); } catch (Throwable ignored) {}
                        }
                    }
                }
            }
        }

        if (tAddr == null || tAddr.isEmpty()) {
            String clean = raw;
            int qIdx = clean.indexOf('?');
            if (qIdx >= 0) clean = clean.substring(0, qIdx);
            int sIdx = clean.indexOf("://");
            if (sIdx >= 0) clean = clean.substring(sIdx + 3);
            int colon = clean.indexOf(':');
            if (colon > 0) {
                tAddr = clean.substring(0, colon).trim();
                try { tPort = Integer.parseInt(clean.substring(colon + 1).trim()); } catch (Throwable ignored) {}
            } else {
                tAddr = clean.trim();
            }
        }

        if (tAddr == null || tAddr.isEmpty()) return null;
        return new String[]{tAddr.trim(), String.valueOf(tPort)};
    }

    public static boolean pyClearAllProxies() {
        final boolean[] okBox = new boolean[]{false};
        try {
            runOnUiSync(new Runnable() {
                @Override
                public void run() {
                    try {
                        ProxyController pc = ProxyController.getInstance();
                        Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                        Method delM = ProxyController.class.getMethod("deleteProxy", piClass);

                        // 1. Delete all proxies via deleteProxy
                        ArrayList<?> list = pc.getProxyList();
                        if (list != null) {
                            for (int i = 0; i < list.size(); i++) {
                                Object pi = list.get(i);
                                if (pi != null) {
                                    try {
                                        delM.invoke(pc, pi);
                                    } catch (Throwable ignored) {}
                                }
                            }
                        }

                        // 2. Clear internal proxyList via reflection
                        try {
                            Field f = ProxyController.class.getDeclaredField("proxyList");
                            f.setAccessible(true);
                            ArrayList<?> internalList = (ArrayList<?>) f.get(pc);
                            if (internalList != null) {
                                internalList.clear();
                            }
                        } catch (Throwable ignored) {}

                        // 3. Clear pinned proxies and custom names
                        try {
                            pc.clearAll();
                        } catch (Throwable ignored) {}

                        // 4. Disable and nullify currentProxy
                        try {
                            Field curF = ProxyController.class.getDeclaredField("currentProxy");
                            curF.setAccessible(true);
                            curF.set(pc, null);
                        } catch (Throwable ignored) {}

                        try {
                            SharedConfig.currentProxy = null;
                            if (SharedConfig.proxyList != null) {
                                SharedConfig.proxyList.clear();
                            }
                        } catch (Throwable ignored) {}

                        try {
                            android.content.SharedPreferences.Editor editor = org.telegram.messenger.MessagesController.getGlobalMainSettings().edit();
                            ProxySettings.EMPTY.toSharedPreferences(editor);
                            editor.putBoolean("proxy_enabled", false);
                            editor.apply();
                        } catch (Throwable ignored) {}

                        lastKnownProxyEnabled = false;
                        try {
                            ConnectionsManager.setProxySettings(false, null);
                        } catch (Throwable ignored) {}

                        // 5. Sync and save
                        try {
                            Method syncM = ProxyController.class.getDeclaredMethod("syncProxyList");
                            syncM.setAccessible(true);
                            syncM.invoke(pc);
                        } catch (Throwable ignored) {}

                        pc.saveProxyList();

                        postProxySettingsChangedOnUi();

                        okBox[0] = true;
                    } catch (Throwable t) {
                        Log.e(TAG, "pyClearAllProxies UI error", t);
                    }
                }
            }, 10000L);
            return okBox[0];
        } catch (Throwable t) {
            Log.e(TAG, "pyClearAllProxies error", t);
            return false;
        }
    }

    public static boolean pyIsProxyAdded(String link) {
        try {
            String[] hp = extractHostAndPort(link);
            if (hp == null) return false;
            String tAddr = hp[0];
            int tPort = Integer.parseInt(hp[1]);

            ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            Field settingsF = piClass.getField("settings");

            if (list != null) {
                for (int i = 0; i < list.size(); i++) {
                    Object pi = list.get(i);
                    if (pi == null) continue;
                    ProxySettings ps = (ProxySettings) settingsF.get(pi);
                    if (ps != null && ps.getAddress() != null) {
                        boolean match = (tPort > 0) ?
                            (ps.getAddress().equalsIgnoreCase(tAddr) && ps.getPort() == tPort) :
                            ps.getAddress().equalsIgnoreCase(tAddr);
                        if (match) return true;
                    }
                }
            }

            try {
                if (SharedConfig.proxyList != null) {
                    for (int i = 0; i < SharedConfig.proxyList.size(); i++) {
                        Object pi = SharedConfig.proxyList.get(i);
                        if (pi == null) continue;
                        ProxySettings ps = (ProxySettings) settingsF.get(pi);
                        if (ps != null && ps.getAddress() != null) {
                            boolean match = (tPort > 0) ?
                                (ps.getAddress().equalsIgnoreCase(tAddr) && ps.getPort() == tPort) :
                                ps.getAddress().equalsIgnoreCase(tAddr);
                            if (match) return true;
                        }
                    }
                }
            } catch (Throwable ignored) {}
        } catch (Throwable t) {
            Log.e(TAG, "pyIsProxyAdded error", t);
        }
        return false;
    }

    public static boolean pyRemoveProxyByLink(final String link) {
        try {
            final String[] hp = extractHostAndPort(link);
            if (hp == null) return false;
            final String tAddr = hp[0];
            final int tPort = Integer.parseInt(hp[1]);
            final boolean[] deletedBox = new boolean[]{false};

            runOnUiSync(new Runnable() {
                @Override
                public void run() {
                    try {
                        ProxyController pc = ProxyController.getInstance();
                        Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                        Field settingsF = piClass.getField("settings");
                        Method delM = ProxyController.class.getMethod("deleteProxy", piClass);

                        ArrayList<?> internalList = null;
                        try {
                            Field f = ProxyController.class.getDeclaredField("proxyList");
                            f.setAccessible(true);
                            internalList = (ArrayList<?>) f.get(pc);
                        } catch (Throwable ignored) {}

                        ArrayList<?> list = pc.getProxyList();
                        boolean deleted = false;

                        if (list != null && !list.isEmpty()) {
                            for (int i = 0; i < list.size(); i++) {
                                Object pi = list.get(i);
                                if (pi == null) continue;
                                ProxySettings ps = (ProxySettings) settingsF.get(pi);
                                if (ps != null && ps.getAddress() != null) {
                                    boolean match = (tPort > 0) ?
                                        (ps.getAddress().equalsIgnoreCase(tAddr) && ps.getPort() == tPort) :
                                        ps.getAddress().equalsIgnoreCase(tAddr);
                                    if (match) {
                                        try {
                                            delM.invoke(pc, pi);
                                            deleted = true;
                                        } catch (Throwable ignored) {
                                            if (internalList != null && internalList.remove(pi)) {
                                                deleted = true;
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        if (!deleted && internalList != null) {
                            for (int i = internalList.size() - 1; i >= 0; i--) {
                                Object pi = internalList.get(i);
                                if (pi == null) continue;
                                ProxySettings ps = (ProxySettings) settingsF.get(pi);
                                if (ps != null && ps.getAddress() != null) {
                                    boolean match = (tPort > 0) ?
                                        (ps.getAddress().equalsIgnoreCase(tAddr) && ps.getPort() == tPort) :
                                        ps.getAddress().equalsIgnoreCase(tAddr);
                                    if (match) {
                                        internalList.remove(i);
                                        deleted = true;
                                    }
                                }
                            }
                        }

                        if (deleted) {
                            try {
                                Method syncM = ProxyController.class.getDeclaredMethod("syncProxyList");
                                syncM.setAccessible(true);
                                syncM.invoke(pc);
                            } catch (Throwable ignored) {}
                            pc.saveProxyList();
                            postProxySettingsChangedOnUi();
                            deletedBox[0] = true;
                        }
                    } catch (Throwable t) {
                        Log.e(TAG, "pyRemoveProxyByLink UI error", t);
                    }
                }
            }, 8000L);
            return deletedBox[0];
        } catch (Throwable t) {
            Log.e(TAG, "pyRemoveProxyByLink error", t);
        }
        return false;
    }

    public static int pyAddAllProxies(final String jsonLinks) {
        final int[] addedBox = new int[]{0};
        try {
            if (jsonLinks == null || jsonLinks.isEmpty()) return 0;
            final JSONArray arr = new JSONArray(jsonLinks);
            if (arr.length() == 0) return 0;

            runOnUiSync(new Runnable() {
                @Override
                public void run() {
                    try {
                        ProxyController pc = ProxyController.getInstance();
                        Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                        Constructor<?> ctor = piClass.getConstructor(ProxySettings.class);
                        Method addM = ProxyController.class.getMethod("addProxy", piClass);
                        Field settingsF = piClass.getField("settings");

                        ArrayList<?> existing = pc.getProxyList();
                        java.util.HashSet<String> seenKeys = new java.util.HashSet<String>();
                        if (existing != null) {
                            for (int j = 0; j < existing.size(); j++) {
                                Object epi = existing.get(j);
                                if (epi == null) continue;
                                ProxySettings eps = (ProxySettings) settingsF.get(epi);
                                if (eps != null && eps.getAddress() != null) {
                                    seenKeys.add(buildSettingsDedupKey(eps));
                                }
                            }
                        }

                        int added = 0;
                        for (int i = 0; i < arr.length(); i++) {
                            String link = arr.optString(i, "");
                            if (link.isEmpty()) continue;
                            ProxySettings settings = parseProxySettingsFromLink(link);
                            if (settings != null && settings.isValid()) {
                                String sk = buildSettingsDedupKey(settings);
                                if (!seenKeys.contains(sk)) {
                                    seenKeys.add(sk);
                                    Object proxyInfo = ctor.newInstance(settings);
                                    addM.invoke(pc, proxyInfo);
                                    added++;
                                }
                            }
                        }
                        if (added > 0) {
                            pc.saveProxyList();
                            postProxySettingsChangedOnUi();
                        }
                        addedBox[0] = added;
                    } catch (Throwable t) {
                        Log.e(TAG, "pyAddAllProxies UI error", t);
                    }
                }
            }, 10000L);
        } catch (Throwable t) {
            Log.e(TAG, "pyAddAllProxies error", t);
        }
        return addedBox[0];
    }

    public static volatile String lastChannelOrderJson = "";
    public static volatile int lastChannelLongClickIdx = -1;

    public static String pyGetLastChannelOrderJson() {
        return lastChannelOrderJson != null ? lastChannelOrderJson : "";
    }

    public static int pyGetLastChannelLongClickIdx() {
        return lastChannelLongClickIdx;
    }

    // ------------------------------------------------------------------
    // Material Design 3 (M3 / Material You) Semantic Color Tokens
    // Supports Android 12+ Dynamic Color with tonal M3 fallback
    // ------------------------------------------------------------------

    public static class M3Palette {
        public final boolean dark;
        public final int surface;
        public final int surfaceContainerLow;
        public final int surfaceContainer;
        public final int surfaceContainerHigh;
        public final int surfaceContainerHighest;

        public final int primary;
        public final int onPrimary;
        public final int primaryContainer;
        public final int onPrimaryContainer;

        public final int secondaryContainer;
        public final int onSecondaryContainer;

        public final int onSurface;
        public final int onSurfaceVariant;
        public final int outline;
        public final int outlineVariant;

        public final int pingFastFg;
        public final int pingFastBg;
        public final int pingMidFg;
        public final int pingMidBg;
        public final int pingSlowFg;
        public final int pingSlowBg;
        public final int errorFg;
        public final int errorBg;

        private static int getSysColor(Context ctx, String name, int fallback) {
            if (ctx != null && Build.VERSION.SDK_INT >= 31) {
                try {
                    int id = ctx.getResources().getIdentifier(name, "color", "android");
                    if (id != 0) {
                        return ctx.getColor(id);
                    }
                } catch (Throwable ignored) {}
            }
            return fallback;
        }

        private static int blend(int color1, int color2, float ratio) {
            float inv = 1.0f - ratio;
            int r = (int) (Color.red(color1) * inv + Color.red(color2) * ratio);
            int g = (int) (Color.green(color1) * inv + Color.green(color2) * ratio);
            int b = (int) (Color.blue(color1) * inv + Color.blue(color2) * ratio);
            return Color.rgb(Math.min(255, Math.max(0, r)), Math.min(255, Math.max(0, g)), Math.min(255, Math.max(0, b)));
        }

        public static M3Palette resolve(Context ctx) {
            boolean isDark = false;
            try {
                isDark = Theme.isCurrentThemeDark();
            } catch (Throwable ignored) {}
            return new M3Palette(ctx, isDark);
        }

        private M3Palette(Context ctx, boolean isDark) {
            this.dark = isDark;
            if (isDark) {
                int n900 = getSysColor(ctx, "system_neutral1_900", 0xFF191C20);
                int n800 = getSysColor(ctx, "system_neutral1_800", 0xFF2E3135);
                int n1000 = getSysColor(ctx, "system_neutral1_1000", 0xFF0C0E12);
                int n100 = getSysColor(ctx, "system_neutral1_100", 0xFFE2E2E9);
                int nv200 = getSysColor(ctx, "system_neutral2_200", 0xFFC4C6D0);
                int nv400 = getSysColor(ctx, "system_neutral2_400", 0xFF8E9099);
                int nv700 = getSysColor(ctx, "system_neutral2_700", 0xFF44474F);

                this.surface = blend(n900, n1000, 0.55f);
                this.surfaceContainerLow = blend(n900, n1000, 0.25f);
                this.surfaceContainer = n900;
                this.surfaceContainerHigh = blend(n900, n800, 0.45f);
                this.surfaceContainerHighest = blend(n900, n800, 0.85f);

                this.primary = getSysColor(ctx, "system_accent1_200", 0xFFB0C6FF);
                this.onPrimary = getSysColor(ctx, "system_accent1_800", 0xFF002D6E);
                this.primaryContainer = getSysColor(ctx, "system_accent1_700", 0xFF28437F);
                this.onPrimaryContainer = getSysColor(ctx, "system_accent1_100", 0xFFD9E2FF);

                this.secondaryContainer = getSysColor(ctx, "system_accent2_700", 0xFF3E4759);
                this.onSecondaryContainer = getSysColor(ctx, "system_accent2_100", 0xFFDAE2F9);

                this.onSurface = n100;
                this.onSurfaceVariant = nv200;
                this.outline = nv400;
                this.outlineVariant = nv700;

                this.pingFastFg = 0xFF5EE0A0;
                this.pingFastBg = 0x2834D399;
                this.pingMidFg = 0xFFFFB25E;
                this.pingMidBg = 0x2EFF9500;
                this.pingSlowFg = 0xFFFF6E68;
                this.pingSlowBg = 0x2EFF5449;
                this.errorFg = 0xFFFF8982;
                this.errorBg = 0x33EF4444;
            } else {
                int n10 = getSysColor(ctx, "system_neutral1_10", 0xFFFBFBFF);
                int n50 = getSysColor(ctx, "system_neutral1_50", 0xFFF0F1F8);
                int n100 = getSysColor(ctx, "system_neutral1_100", 0xFFE3E5EE);
                int n900 = getSysColor(ctx, "system_neutral1_900", 0xFF1A1B20);
                int nv700 = getSysColor(ctx, "system_neutral2_700", 0xFF45464F);
                int nv500 = getSysColor(ctx, "system_neutral2_500", 0xFF757780);
                int nv200 = getSysColor(ctx, "system_neutral2_200", 0xFFC5C6D0);

                this.surface = blend(n10, n50, 0.25f);
                this.surfaceContainerLow = blend(n10, n50, 0.55f);
                this.surfaceContainer = n50;
                this.surfaceContainerHigh = blend(n50, n100, 0.50f);
                this.surfaceContainerHighest = n100;

                this.primary = getSysColor(ctx, "system_accent1_600", 0xFF3E5AA9);
                this.onPrimary = 0xFFFFFFFF;
                this.primaryContainer = getSysColor(ctx, "system_accent1_100", 0xFFD9E2FF);
                this.onPrimaryContainer = getSysColor(ctx, "system_accent1_900", 0xFF001945);

                this.secondaryContainer = getSysColor(ctx, "system_accent2_100", 0xFFDAE2F9);
                this.onSecondaryContainer = getSysColor(ctx, "system_accent2_900", 0xFF131C2B);

                this.onSurface = n900;
                this.onSurfaceVariant = nv700;
                this.outline = nv500;
                this.outlineVariant = nv200;

                this.pingFastFg = 0xFF147A4B;
                this.pingFastBg = 0x1E10B981;
                this.pingMidFg = 0xFFC25E00;
                this.pingMidBg = 0x1FED6C02;
                this.pingSlowFg = 0xFFC62828;
                this.pingSlowBg = 0x1FD32F2F;
                this.errorFg = 0xFFB3261E;
                this.errorBg = 0x22DC2626;
            }
        }
    }

    public static Drawable createM3Ripple(int bgColor, int rippleColor, float topRadiusDp, float bottomRadiusDp, int strokeColor) {
        float tR = AndroidUtilities.dp(topRadiusDp);
        float bR = AndroidUtilities.dp(bottomRadiusDp);
        float[] radii = new float[] { tR, tR, tR, tR, bR, bR, bR, bR };

        GradientDrawable content = new GradientDrawable();
        content.setColor(bgColor);
        content.setCornerRadii(radii);
        if (strokeColor != 0) {
            content.setStroke(AndroidUtilities.dp(1), strokeColor);
        }

        GradientDrawable mask = new GradientDrawable();
        mask.setColor(0xFFFFFFFF);
        mask.setCornerRadii(radii);

        return new RippleDrawable(ColorStateList.valueOf(rippleColor), content, mask);
    }

    public static GradientDrawable createM3Shape(int bgColor, float topRadiusDp, float bottomRadiusDp, int strokeColor) {
        float tR = AndroidUtilities.dp(topRadiusDp);
        float bR = AndroidUtilities.dp(bottomRadiusDp);
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(bgColor);
        gd.setCornerRadii(new float[] { tR, tR, tR, tR, bR, bR, bR, bR });
        if (strokeColor != 0) {
            gd.setStroke(AndroidUtilities.dp(1), strokeColor);
        }
        return gd;
    }

    public static View pyCreateReorderableChannelsView(
            final Context ctx,
            final String channelsJson,
            final int defaultDepthDays,
            final Runnable onChanged,
            final Runnable onLongClick) {
        try {
            final org.json.JSONArray arr = new org.json.JSONArray(channelsJson != null ? channelsJson : "[]");
            final java.util.ArrayList<org.json.JSONObject> items = new java.util.ArrayList<org.json.JSONObject>();
            for (int i = 0; i < arr.length(); i++) {
                items.add(arr.getJSONObject(i));
            }

            final M3Palette pal = M3Palette.resolve(ctx);
            final int rippleColor = (pal.onSurface & 0x00FFFFFF) | 0x1A000000;

            final android.widget.LinearLayout container = new android.widget.LinearLayout(ctx);
            container.setOrientation(android.widget.LinearLayout.VERTICAL);
            container.setPadding(AndroidUtilities.dp(12), AndroidUtilities.dp(6), AndroidUtilities.dp(12), AndroidUtilities.dp(6));
            container.setClipToPadding(false);
            container.setLayoutParams(new android.view.ViewGroup.LayoutParams(
                    android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                    android.view.ViewGroup.LayoutParams.WRAP_CONTENT));

            boolean ru = true;
            try {
                Locale loc = LocaleController.getInstance().getCurrentLocale();
                String lang = loc != null ? loc.getLanguage() : "";
                ru = lang != null && (lang.toLowerCase().startsWith("ru") || lang.toLowerCase().startsWith("uk") || lang.toLowerCase().startsWith("be"));
            } catch (Throwable ignored) {}
            final boolean isRu = ru;

            final Runnable notifySave = new Runnable() {
                @Override
                public void run() {
                    org.json.JSONArray out = new org.json.JSONArray();
                    for (org.json.JSONObject o : items) out.put(o);
                    lastChannelOrderJson = out.toString();
                    if (onChanged != null) {
                        onChanged.run();
                    }
                }
            };

            final java.util.ArrayList<android.view.View> rowViews = new java.util.ArrayList<android.view.View>();

            final Runnable refreshSegmentShapes = new Runnable() {
                @Override
                public void run() {
                    int n = rowViews.size();
                    for (int k = 0; k < n; k++) {
                        android.view.View rv = rowViews.get(k);
                        float topR = (k == 0) ? 20f : 6f;
                        float botR = (k == n - 1) ? 20f : 6f;
                        rv.setBackground(createM3Ripple(pal.surfaceContainer, rippleColor, topR, botR, 0));
                        android.view.ViewGroup.LayoutParams rawLp = rv.getLayoutParams();
                        if (rawLp instanceof android.widget.LinearLayout.LayoutParams) {
                            ((android.widget.LinearLayout.LayoutParams) rawLp).bottomMargin = (k < n - 1) ? AndroidUtilities.dp(2) : 0;
                            rv.setLayoutParams(rawLp);
                        }
                    }
                }
            };

            for (int i = 0; i < items.size(); i++) {
                final org.json.JSONObject item = items.get(i);
                final android.widget.LinearLayout row = new android.widget.LinearLayout(ctx);
                row.setOrientation(android.widget.LinearLayout.HORIZONTAL);
                row.setGravity(android.view.Gravity.CENTER_VERTICAL);
                row.setPadding(AndroidUtilities.dp(12), AndroidUtilities.dp(12), AndroidUtilities.dp(16), AndroidUtilities.dp(12));
                row.setElevation(0f);
                row.setClickable(true);
                row.setFocusable(true);
                android.widget.LinearLayout.LayoutParams rowLp = new android.widget.LinearLayout.LayoutParams(
                        android.widget.LinearLayout.LayoutParams.MATCH_PARENT,
                        android.widget.LinearLayout.LayoutParams.WRAP_CONTENT);
                rowLp.bottomMargin = (i < items.size() - 1) ? AndroidUtilities.dp(2) : 0;
                row.setLayoutParams(rowLp);

                android.widget.TextView handle = new android.widget.TextView(ctx);
                handle.setText("≡");
                handle.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 20);
                handle.setGravity(android.view.Gravity.CENTER);
                handle.setTextColor(pal.onSurfaceVariant);
                handle.setBackground(createM3Shape(pal.surfaceContainerHigh, 999f, 999f, 0));
                android.widget.LinearLayout.LayoutParams hLp = new android.widget.LinearLayout.LayoutParams(
                        AndroidUtilities.dp(34), AndroidUtilities.dp(34));
                hLp.rightMargin = AndroidUtilities.dp(12);
                row.addView(handle, hLp);

                android.widget.LinearLayout textCol = new android.widget.LinearLayout(ctx);
                textCol.setOrientation(android.widget.LinearLayout.VERTICAL);

                android.widget.TextView titleTv = new android.widget.TextView(ctx);
                titleTv.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 15.5f);
                titleTv.setTypeface(Typeface.DEFAULT_BOLD);
                titleTv.setSingleLine(true);
                titleTv.setEllipsize(android.text.TextUtils.TruncateAt.END);
                titleTv.setTextColor(pal.onSurface);
                textCol.addView(titleTv);

                final android.widget.TextView subTv = new android.widget.TextView(ctx);
                subTv.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 12.5f);
                subTv.setSingleLine(true);
                subTv.setEllipsize(android.text.TextUtils.TruncateAt.END);
                subTv.setTextColor(pal.onSurfaceVariant);
                subTv.setPadding(0, AndroidUtilities.dp(2), 0, 0);
                textCol.addView(subTv);

                android.widget.LinearLayout.LayoutParams tLp = new android.widget.LinearLayout.LayoutParams(
                        0, android.view.ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f);
                tLp.rightMargin = AndroidUtilities.dp(10);
                row.addView(textCol, tLp);

                final org.telegram.ui.Components.Switch sw = new org.telegram.ui.Components.Switch(ctx);
                sw.setClickable(false);
                sw.setFocusable(false);
                row.addView(sw, new android.widget.LinearLayout.LayoutParams(
                        AndroidUtilities.dp(37), AndroidUtilities.dp(20)));

                final int flag = item.optInt("flag", 1);
                String depthStr;
                if (flag == 1) depthStr = isRu ? ("По умолч. (" + defaultDepthDays + " дн.)") : ("Default (" + defaultDepthDays + "d)");
                else if (flag == 0) depthStr = isRu ? "Только последний пост" : "Last post only";
                else if (flag == 2) depthStr = isRu ? "1 день" : "1 day";
                else if (flag == 3) depthStr = isRu ? "3 дня" : "3 days";
                else if (flag == 4) depthStr = isRu ? "7 дней" : "7 days";
                else depthStr = isRu ? (defaultDepthDays + " дн.") : (defaultDepthDays + "d");
                final String finalDepth = depthStr;

                String disp = item.optString("display", item.optString("chat", ""));
                boolean enabled = item.optBoolean("enabled", true);
                titleTv.setText(disp);
                subTv.setText((enabled ? (isRu ? "Включен" : "Enabled") : (isRu ? "Отключен" : "Disabled")) + " • " + finalDepth);
                sw.setChecked(enabled, false);

                row.setOnClickListener(new android.view.View.OnClickListener() {
                    @Override
                    public void onClick(android.view.View v) {
                        try { v.performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP); } catch (Throwable ignored) {}
                        boolean nv = !item.optBoolean("enabled", true);
                        try { item.put("enabled", nv); } catch (Throwable ignored) {}
                        sw.setChecked(nv, true);
                        subTv.setText((nv ? (isRu ? "Включен" : "Enabled") : (isRu ? "Отключен" : "Disabled")) + " • " + finalDepth);
                        notifySave.run();
                    }
                });

                row.setOnLongClickListener(new android.view.View.OnLongClickListener() {
                    @Override
                    public boolean onLongClick(android.view.View v) {
                        try { v.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); } catch (Throwable ignored) {}
                        int pos = rowViews.indexOf(row);
                        if (pos >= 0 && onLongClick != null) {
                            lastChannelLongClickIdx = pos;
                            onLongClick.run();
                        }
                        return true;
                    }
                });

                handle.setOnTouchListener(new android.view.View.OnTouchListener() {
                    private float lastRawY = 0f;
                    private boolean dragging = false;

                    @Override
                    public boolean onTouch(android.view.View v, android.view.MotionEvent ev) {
                        int action = ev.getActionMasked();
                        if (action == android.view.MotionEvent.ACTION_DOWN) {
                            dragging = true;
                            lastRawY = ev.getRawY();
                            try { v.performHapticFeedback(HapticFeedbackConstants.LONG_PRESS); } catch (Throwable ignored) {}
                            try {
                                android.view.ViewParent p = container.getParent();
                                while (p != null) {
                                    p.requestDisallowInterceptTouchEvent(true);
                                    p = p.getParent();
                                }
                            } catch (Throwable ignored) {}
                            try {
                                row.setElevation(AndroidUtilities.dp(4));
                                row.setBackground(createM3Shape(pal.surfaceContainerHigh, 20f, 20f, 0));
                                row.bringToFront();
                            } catch (Throwable ignored) {}
                            return true;
                        } else if (action == android.view.MotionEvent.ACTION_MOVE && dragging) {
                            float curY = ev.getRawY();
                            float dy = curY - lastRawY;
                            lastRawY = curY;
                            float newTy = row.getTranslationY() + dy;
                            row.setTranslationY(newTy);

                            int idx = rowViews.indexOf(row);
                            int rowH = row.getHeight() > 0 ? row.getHeight() : AndroidUtilities.dp(58);
                            if (newTy > rowH * 0.55f && idx >= 0 && idx < rowViews.size() - 1) {
                                int nextIdx = idx + 1;
                                java.util.Collections.swap(items, idx, nextIdx);
                                java.util.Collections.swap(rowViews, idx, nextIdx);
                                container.removeView(row);
                                container.addView(row, nextIdx);
                                row.setTranslationY(newTy - rowH);
                                try { v.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); } catch (Throwable ignored) {}
                            } else if (newTy < -rowH * 0.55f && idx > 0) {
                                int prevIdx = idx - 1;
                                java.util.Collections.swap(items, idx, prevIdx);
                                java.util.Collections.swap(rowViews, idx, prevIdx);
                                container.removeView(row);
                                container.addView(row, prevIdx);
                                row.setTranslationY(newTy + rowH);
                                try { v.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK); } catch (Throwable ignored) {}
                            }
                            return true;
                        } else if (action == android.view.MotionEvent.ACTION_UP || action == android.view.MotionEvent.ACTION_CANCEL) {
                            if (dragging) {
                                dragging = false;
                                try {
                                    android.view.ViewParent p = container.getParent();
                                    while (p != null) {
                                        p.requestDisallowInterceptTouchEvent(false);
                                        p = p.getParent();
                                    }
                                } catch (Throwable ignored) {}
                                row.animate().translationY(0f).setDuration(150).start();
                                try {
                                    row.setElevation(0f);
                                    refreshSegmentShapes.run();
                                } catch (Throwable ignored) {}
                                notifySave.run();
                            }
                            return true;
                        }
                        return false;
                    }
                });

                rowViews.add(row);
                container.addView(row);
            }

            refreshSegmentShapes.run();
            return container;
        } catch (Throwable t) {
            Log.e(TAG, "pyCreateReorderableChannelsView error", t);
            return null;
        }
    }

    public static void pyOpenProxyInTelegram(Context context, String link) {
        try {
            if (link == null || link.isEmpty() || context == null) return;
            Browser.openUrl(context, link);
        } catch (Throwable t) {
            try {
                Uri uri = Uri.parse(link);
                Intent intent = new Intent(Intent.ACTION_VIEW, uri);
                intent.setPackage(context.getPackageName());
                if (!(context instanceof Activity)) {
                    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                }
                context.startActivity(intent);
            } catch (Throwable ignored) {}
        }
    }

    public static int pyGetConnectionState() {
        try {
            int account = UserConfig.selectedAccount;
            return ConnectionsManager.getInstance(account).getConnectionState();
        } catch (Throwable t) {
            return -1;
        }
    }

    public static boolean pyIsVpnActive() {
        try {
            Context ctx = org.telegram.messenger.ApplicationLoader.applicationContext;
            if (ctx == null) return false;
            android.net.ConnectivityManager cm = (android.net.ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return false;
            if (Build.VERSION.SDK_INT >= 23) {
                android.net.Network active = cm.getActiveNetwork();
                if (active != null) {
                    android.net.NetworkCapabilities nc = cm.getNetworkCapabilities(active);
                    if (nc != null && nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) {
                        return true;
                    }
                }
            }
            if (Build.VERSION.SDK_INT >= 21) {
                android.net.Network[] nets = cm.getAllNetworks();
                if (nets != null) {
                    for (int i = 0; i < nets.length; i++) {
                        android.net.NetworkCapabilities nc = cm.getNetworkCapabilities(nets[i]);
                        if (nc != null && nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) {
                            return true;
                        }
                    }
                }
            }
        } catch (Throwable ignored) {}
        return false;
    }

    public static String pyGetNetworkSignature() {
        try {
            Context ctx = org.telegram.messenger.ApplicationLoader.applicationContext;
            if (ctx == null) return "unknown";
            android.net.ConnectivityManager cm = (android.net.ConnectivityManager) ctx.getSystemService(Context.CONNECTIVITY_SERVICE);
            if (cm == null) return "unknown";
            boolean vpn = pyIsVpnActive();
            String transport = "none";
            String netId = "";
            if (Build.VERSION.SDK_INT >= 23) {
                android.net.Network active = cm.getActiveNetwork();
                if (active == null) {
                    return "none";
                }
                android.net.NetworkCapabilities nc = cm.getNetworkCapabilities(active);
                if (nc == null || !nc.hasCapability(android.net.NetworkCapabilities.NET_CAPABILITY_INTERNET)) {
                    return "none";
                }
                netId = String.valueOf(active.hashCode());
                if (nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_WIFI)) {
                    transport = "wifi";
                } else if (nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_CELLULAR)) {
                    transport = "mobile";
                } else if (nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_ETHERNET)) {
                    transport = "ethernet";
                } else if (nc.hasTransport(android.net.NetworkCapabilities.TRANSPORT_VPN)) {
                    transport = "vpn_only";
                } else {
                    transport = "other";
                }
            } else {
                android.net.NetworkInfo ni = cm.getActiveNetworkInfo();
                if (ni == null || !ni.isConnected()) {
                    return "none";
                }
                int t = ni.getType();
                if (t == android.net.ConnectivityManager.TYPE_WIFI) transport = "wifi";
                else if (t == android.net.ConnectivityManager.TYPE_MOBILE) transport = "mobile";
                else transport = "other";
            }
            return transport + (vpn ? ":vpn" : ":direct") + (netId.isEmpty() ? "" : (":" + netId));
        } catch (Throwable ignored) {}
        return "unknown";
    }

    public static boolean pyTryEnableAliveSavedProxy(int timeoutMs) {
        try {
            ProxySettings working = findFirstAliveProxy(timeoutMs > 0 ? timeoutMs : 1500);
            if (working != null && working.isValid()) {
                applyProxySettings(working, true);
                return true;
            }
        } catch (Throwable t) {
            Log.e(TAG, "pyTryEnableAliveSavedProxy error", t);
        }
        return false;
    }

    public static boolean pyTryEnableAliveSavedProxy(long timeoutMs) {
        return pyTryEnableAliveSavedProxy((int) timeoutMs);
    }

    public static boolean pyApplyProxy(String link) {
        try {
            ProxySettings settings = parseProxySettingsFromLink(link);
            if (settings != null && settings.isValid()) {
                applyProxySettings(settings, true);
                return true;
            }
        } catch (Throwable t) {
            Log.e(TAG, "pyApplyProxy error", t);
        }
        return false;
    }

    public static int pyCheckProxy(String type, String host, int port, int timeoutMs) {
        Socket socket = null;
        try {
            String checkHost = host != null ? host.trim() : "";
            int slashIdx = checkHost.indexOf('/');
            if (slashIdx > 0) {
                checkHost = checkHost.substring(0, slashIdx);
            }
            if (checkHost.isEmpty()) return -1;
            int effTimeout = Math.max(500, timeoutMs);
            int checkPort = (port > 0) ? port : 443;
            long startTime = System.currentTimeMillis();
            socket = new Socket();
            socket.setSoTimeout(effTimeout);
            socket.connect(new InetSocketAddress(checkHost, checkPort), effTimeout);
            long ping = System.currentTimeMillis() - startTime;

            if ("SOCKS5".equalsIgnoreCase(type)) {
                OutputStream os = socket.getOutputStream();
                InputStream is = socket.getInputStream();
                os.write(new byte[]{0x05, 0x02, 0x00, 0x02});
                os.flush();
                byte[] response = new byte[2];
                int read = is.read(response);
                if (read >= 2 && response[0] == 0x05 && response[1] != (byte) 0xFF) {
                    return (int) Math.max(1L, ping);
                }
                return -1;
            } else {
                return (int) Math.max(1L, ping);
            }
        } catch (Throwable t) {
            return -1;
        } finally {
            if (socket != null) {
                try {
                    socket.close();
                } catch (Throwable ignored) {}
            }
        }
    }

    public static int pyCheckProxy(String type, String host, long port, long timeoutMs) {
        return pyCheckProxy(type, host, (int) port, (int) timeoutMs);
    }

    public static String pyGetCachedCountry(String host) {
        if (host == null || host.trim().isEmpty()) {
            return "{}";
        }
        String h = host.trim().toLowerCase();
        int slashIdx = h.indexOf('/');
        if (slashIdx > 0) {
            h = h.substring(0, slashIdx);
        }
        String cached = GEO_CACHE.get(h);
        return cached != null ? cached : "{}";
    }

    public static String pyResolveCountry(String host) {
        if (host == null || host.trim().isEmpty()) {
            return "{}";
        }
        String h = host.trim().toLowerCase();
        int slashIdx = h.indexOf('/');
        if (slashIdx > 0) {
            h = h.substring(0, slashIdx);
        }
        if (h.isEmpty()) return "{}";
        String cached = GEO_CACHE.get(h);
        if (cached != null) return cached;

        String ip = h;
        try {
            InetAddress addr = InetAddress.getByName(ip);
            if (addr != null) {
                ip = addr.getHostAddress();
                cached = GEO_CACHE.get(ip);
                if (cached != null) {
                    putGeoCache(h, cached);
                    return cached;
                }
            }
        } catch (Throwable ignored) {}

        // 1. Try https://api.country.is/{ip} (HTTPS, fast, no rate limit)
        HttpURLConnection conn = null;
        try {
            URL url = new URL("https://api.country.is/" + ip);
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(1500);
            conn.setReadTimeout(1500);
            conn.setRequestProperty("User-Agent", "Mozilla/5.0");
            if (conn.getResponseCode() == 200) {
                BufferedReader reader = new BufferedReader(new InputStreamReader(conn.getInputStream(), "UTF-8"));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) sb.append(line);
                reader.close();
                JSONObject json = new JSONObject(sb.toString());
                String code = json.optString("country", "").trim().toUpperCase();
                if (!code.isEmpty() && code.length() == 2 && !"ZZ".equals(code)) {
                    String name = "";
                    try {
                        Locale loc = new Locale("", code);
                        name = loc.getDisplayCountry(new Locale("ru"));
                        if (name == null || name.isEmpty() || name.equalsIgnoreCase(code)) {
                            name = loc.getDisplayCountry(Locale.ENGLISH);
                        }
                    } catch (Throwable ignored) {}
                    if (name == null || name.isEmpty()) name = code;

                    JSONObject out = new JSONObject();
                    out.put("country", name);
                    out.put("country_code", code);
                    String resStr = out.toString();
                    putGeoCache(h, resStr);
                    putGeoCache(ip, resStr);
                    return resStr;
                }
            }
        } catch (Throwable ignored) {
        } finally {
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }

        // 2. Try https://freeipapi.com/api/json/{ip} (HTTPS)
        try {
            URL url = new URL("https://freeipapi.com/api/json/" + ip);
            conn = (HttpURLConnection) url.openConnection();
            conn.setConnectTimeout(1500);
            conn.setReadTimeout(1500);
            conn.setRequestProperty("User-Agent", "Mozilla/5.0");
            if (conn.getResponseCode() == 200) {
                BufferedReader reader = new BufferedReader(new InputStreamReader(conn.getInputStream(), "UTF-8"));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = reader.readLine()) != null) sb.append(line);
                reader.close();
                JSONObject json = new JSONObject(sb.toString());
                String code = json.optString("countryCode", "").trim().toUpperCase();
                String countryName = json.optString("countryName", "").trim();
                if (!code.isEmpty() && code.length() == 2) {
                    try {
                        Locale loc = new Locale("", code);
                        String ruName = loc.getDisplayCountry(new Locale("ru"));
                        if (ruName != null && !ruName.isEmpty() && !ruName.equalsIgnoreCase(code)) {
                            countryName = ruName;
                        }
                    } catch (Throwable ignored) {}

                    JSONObject out = new JSONObject();
                    out.put("country", countryName);
                    out.put("country_code", code);
                    String resStr = out.toString();
                    putGeoCache(h, resStr);
                    putGeoCache(ip, resStr);
                    return resStr;
                }
            }
        } catch (Throwable ignored) {
        } finally {
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }

        return "{}";
    }

    private static ProxySettings parseProxySettingsFromLink(String link) {
        if (link == null || link.trim().isEmpty()) return null;
        String norm = link.trim();
        if (norm.startsWith("tg:proxy?")) norm = "tg://proxy?" + norm.substring(9);
        else if (norm.startsWith("tg:socks?")) norm = "tg://socks?" + norm.substring(9);
        else if (norm.startsWith("tg:webproxy?")) norm = "tg://webproxy?" + norm.substring(12);
        try {
            return ProxySettings.fromUri(Uri.parse(norm));
        } catch (Throwable ignored) {
            return null;
        }
    }

    // Match tgnet's PROXY_CONNECTIONS_COUNT (4) and WebProxyConnectionTester's serial queue (1)
    private static final java.util.concurrent.Semaphore REAL_CHECK_SEM = new java.util.concurrent.Semaphore(4);
    private static final java.util.concurrent.Semaphore WEB_CHECK_SEM = new java.util.concurrent.Semaphore(1);

    private static int checkProxyReal(final ProxySettings settings, int timeoutMs) {
        if (settings == null || !settings.isValid()) return -1;
        final boolean isWeb = settings.getType() == ProxySettings.Type.WEB;
        final java.util.concurrent.Semaphore sem = isWeb ? WEB_CHECK_SEM : REAL_CHECK_SEM;
        boolean acquired = false;
        try {
            sem.acquire();
            acquired = true;
            if (Thread.currentThread().isInterrupted()) {
                return -1;
            }
            final long[] result = new long[]{-1L};
            final CountDownLatch latch = new CountDownLatch(1);
            final int account = UserConfig.selectedAccount;
            ConnectionsManager.getInstance(account).checkProxy(settings, new RequestTimeDelegate() {
                @Override
                public void run(long time) {
                    result[0] = time;
                    latch.countDown();
                }
            });
            long waitMs = isWeb
                    ? Math.max(32000L, (long) timeoutMs * 4L)
                    : Math.max(12000L, (long) timeoutMs + 8000L);
            boolean finished = latch.await(waitMs, TimeUnit.MILLISECONDS);
            if (!finished) return -1;
            return result[0] >= 0 ? (int) result[0] : -1;
        } catch (InterruptedException ie) {
            Thread.currentThread().interrupt();
            return -1;
        } catch (Throwable t) {
            Log.e(TAG, "checkProxyReal error", t);
            return -1;
        } finally {
            if (acquired) {
                sem.release();
            }
        }
    }

    private static boolean probeWebProxyTls(ProxySettings ps, int timeoutMs) {
        if (ps == null || ps.getType() != ProxySettings.Type.WEB) return true;
        HttpURLConnection conn = null;
        try {
            String addr = ps.getAddress();
            int sl = addr.indexOf('/');
            String host = sl >= 0 ? addr.substring(0, sl) : addr;
            String path = sl >= 0 ? addr.substring(sl + 1) : "";
            String bridgePath = path.isEmpty() ? "/" : "/" + path + "/";
            URL url = new URL("https://" + host + bridgePath);
            conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("HEAD");
            conn.setInstanceFollowRedirects(false);
            int to = Math.min(Math.max(800, timeoutMs), 1800);
            conn.setConnectTimeout(to);
            conn.setReadTimeout(to);
            int code = conn.getResponseCode();
            return code > 0 && code < 500;
        } catch (Throwable ignored) {
            return false;
        } finally {
            if (conn != null) {
                try { conn.disconnect(); } catch (Throwable ignored) {}
            }
        }
    }

    public static String pyBatchCheck(String jsonProxies, int timeoutMs) {
        try {
            JSONArray arr = new JSONArray(jsonProxies);
            int len = arr.length();
            if (len == 0) return "[]";

            final int effTimeout = Math.max(1500, timeoutMs);
            final int tcpTimeout = Math.min(effTimeout, 1500);

            // Stage 1: fast parallel TCP (+ HTTPS bridge probe for WebProxy) pre-filter
            List<Future<JSONObject>> tcpFutures = new ArrayList<Future<JSONObject>>();

            for (int i = 0; i < len; i++) {
                final JSONObject item = arr.getJSONObject(i);
                tcpFutures.add(sTcpPool.submit(new Callable<JSONObject>() {
                    @Override
                    public JSONObject call() {
                        try {
                            String type = item.optString("type", "MTProto");
                            String server = item.optString("server", "");
                            int port = item.optInt("port", 0);
                            if (port <= 0 && "WebProxy".equalsIgnoreCase(type)) {
                                port = 443;
                            }
                            if (server.isEmpty() || port <= 0) return null;

                            String link = item.optString("link", "");
                            if (link.isEmpty()) link = item.optString("url", "");
                            ProxySettings ps = parseProxySettingsFromLink(link);
                            if (ps == null || !ps.isValid()) return null;

                            int tcpPing = pyCheckProxy(type, server, port, tcpTimeout);
                            if (tcpPing < 0) return null;

                            if (ps.getType() == ProxySettings.Type.WEB && !probeWebProxyTls(ps, tcpTimeout)) {
                                return null;
                            }

                            JSONObject out = new JSONObject(item.toString());
                            out.put("_tcp_ping", tcpPing);
                            out.put("_link_resolved", link);
                            return out;
                        } catch (Throwable ignored) {}
                        return null;
                    }
                }));
            }

            List<JSONObject> tcpPassed = new ArrayList<JSONObject>();
            long tcpDeadline = System.currentTimeMillis() + tcpTimeout + 1500L;
            for (Future<JSONObject> f : tcpFutures) {
                try {
                    long rem = tcpDeadline - System.currentTimeMillis();
                    if (rem <= 0) {
                        f.cancel(true);
                        continue;
                    }
                    JSONObject res = f.get(rem, TimeUnit.MILLISECONDS);
                    if (res != null) {
                        tcpPassed.add(res);
                    }
                } catch (Throwable ignored) {
                    try { f.cancel(true); } catch (Throwable ignored2) {}
                }
            }

            if (tcpPassed.isEmpty()) return "[]";

            // Sort fastest TCP responders first so tgnet checks best candidates first
            Collections.sort(tcpPassed, new Comparator<JSONObject>() {
                @Override
                public int compare(JSONObject a, JSONObject b) {
                    return Integer.compare(a.optInt("_tcp_ping", 99999), b.optInt("_tcp_ping", 99999));
                }
            });

            // Separate fast MTProto/SOCKS5 from serial WebProxy checks so WebView never blocks or hangs scan
            List<JSONObject> fastPassed = new ArrayList<JSONObject>();
            List<JSONObject> webPassed = new ArrayList<JSONObject>();
            for (JSONObject item : tcpPassed) {
                if ("WebProxy".equalsIgnoreCase(item.optString("type", ""))) {
                    webPassed.add(item);
                } else {
                    fastPassed.add(item);
                }
            }

            List<Future<JSONObject>> realFutures = new ArrayList<Future<JSONObject>>();
            if (!fastPassed.isEmpty()) {
                for (final JSONObject item : fastPassed) {
                    realFutures.add(sRealPool.submit(new Callable<JSONObject>() {
                        @Override
                        public JSONObject call() {
                            try {
                                String link = item.optString("_link_resolved", "");
                                ProxySettings ps = parseProxySettingsFromLink(link);
                                if (ps == null || !ps.isValid()) return null;
                                int realPing = checkProxyReal(ps, effTimeout);
                                if (realPing < 0) return null;

                                item.remove("_tcp_ping");
                                item.remove("_link_resolved");
                                item.put("ping", realPing);
                                return item;
                            } catch (Throwable ignored) {}
                            return null;
                        }
                    }));
                }
            }

            List<Future<JSONObject>> webFutures = new ArrayList<Future<JSONObject>>();
            ExecutorService webPool = null;
            if (!webPassed.isEmpty()) {
                int webLimit = Math.min(webPassed.size(), 3);
                webPool = Executors.newSingleThreadExecutor();
                for (int w = 0; w < webLimit; w++) {
                    final JSONObject item = webPassed.get(w);
                    webFutures.add(webPool.submit(new Callable<JSONObject>() {
                        @Override
                        public JSONObject call() {
                            try {
                                String link = item.optString("_link_resolved", "");
                                ProxySettings ps = parseProxySettingsFromLink(link);
                                if (ps == null || !ps.isValid()) return null;
                                int realPing = checkProxyReal(ps, effTimeout);
                                if (realPing < 0) return null;

                                item.remove("_tcp_ping");
                                item.remove("_link_resolved");
                                item.put("ping", realPing);
                                return item;
                            } catch (Throwable ignored) {}
                            return null;
                        }
                    }));
                }
                webPool.shutdown();
            }

            List<JSONObject> alive = new ArrayList<JSONObject>();
            for (Future<JSONObject> f : realFutures) {
                try {
                    JSONObject res = f.get();
                    if (res != null) {
                        alive.add(res);
                    }
                } catch (Throwable ignored) {}
            }
            if (!webFutures.isEmpty()) {
                long webDeadline = System.currentTimeMillis() + 14000L;
                for (Future<JSONObject> wf : webFutures) {
                    try {
                        long rem = webDeadline - System.currentTimeMillis();
                        if (rem <= 0) {
                            wf.cancel(true);
                            continue;
                        }
                        JSONObject res = wf.get(rem, TimeUnit.MILLISECONDS);
                        if (res != null) {
                            alive.add(res);
                        }
                    } catch (Throwable ignored) {
                        try { wf.cancel(true); } catch (Throwable ignored2) {}
                    }
                }
                if (webPool != null) {
                    webPool.shutdownNow();
                }
            }

            Collections.sort(alive, new Comparator<JSONObject>() {
                @Override
                public int compare(JSONObject a, JSONObject b) {
                    return Integer.compare(a.optInt("ping", 99999), b.optInt("ping", 99999));
                }
            });

            for (JSONObject o : alive) {
                String server = o.optString("server", "").trim().toLowerCase();
                int sl = server.indexOf('/');
                if (sl > 0) server = server.substring(0, sl);
                if (!server.isEmpty() && !o.has("country")) {
                    String cached = GEO_CACHE.get(server);
                    if (cached != null) {
                        try {
                            JSONObject geoJson = new JSONObject(cached);
                            o.put("country", geoJson.optString("country", "Unknown"));
                            o.put("country_code", geoJson.optString("country_code", ""));
                        } catch (Throwable ignored) {}
                    }
                }
            }

            JSONArray out = new JSONArray();
            for (JSONObject o : alive) {
                out.put(o);
            }
            return out.toString();
        } catch (Throwable t) {
            Log.e(TAG, "pyBatchCheck error", t);
            return "[]";
        }
    }

    public static String pyBatchCheck(String jsonProxies, long timeoutMs) {
        return pyBatchCheck(jsonProxies, (int) timeoutMs);
    }

    public static String pyBatchCheckFirstAlive(String jsonProxies, int timeoutMs, boolean skipAdded) {
        try {
            JSONArray arr = new JSONArray(jsonProxies);
            int len = arr.length();
            if (len == 0) return "";

            java.util.HashSet<String> existingKeys = new java.util.HashSet<String>();
            if (skipAdded) {
                try {
                    ProxyController pc = ProxyController.getInstance();
                    ArrayList<?> curList = pc.getProxyList();
                    Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                    Field settingsF = piClass.getField("settings");
                    if (curList != null) {
                        for (int i = 0; i < curList.size(); i++) {
                            Object pi = curList.get(i);
                            if (pi == null) continue;
                            ProxySettings eps = (ProxySettings) settingsF.get(pi);
                            if (eps != null && eps.getAddress() != null) {
                                if (eps.getType() == ProxySettings.Type.WEB) {
                                    existingKeys.add(("web:" + eps.getAddress()).toLowerCase());
                                } else {
                                    existingKeys.add((eps.getAddress() + ":" + eps.getPort()).toLowerCase());
                                }
                            }
                        }
                    }
                } catch (Throwable ignored) {}
            }

            List<JSONObject> fastCheck = new ArrayList<JSONObject>();
            List<JSONObject> webCheck = new ArrayList<JSONObject>();
            for (int i = 0; i < len; i++) {
                JSONObject item = arr.getJSONObject(i);
                String type = item.optString("type", "MTProto");
                String srv = item.optString("server", "").trim();
                int prt = item.optInt("port", 443);
                if (prt <= 0) prt = 443;
                if (srv.isEmpty()) continue;
                if (skipAdded) {
                    String k = "WebProxy".equalsIgnoreCase(type)
                            ? ("web:" + srv).toLowerCase()
                            : (srv + ":" + prt).toLowerCase();
                    if (existingKeys.contains(k)) {
                        continue;
                    }
                }
                if ("WebProxy".equalsIgnoreCase(type)) {
                    if (webCheck.size() < 4) webCheck.add(item);
                } else {
                    fastCheck.add(item);
                }
            }
            List<JSONObject> toCheck = new ArrayList<JSONObject>(fastCheck.size() + webCheck.size());
            toCheck.addAll(fastCheck);
            toCheck.addAll(webCheck);
            if (toCheck.isEmpty()) return "";

            final int effTimeout = Math.max(1500, timeoutMs);
            final int tcpTimeout = Math.min(effTimeout, 2200);
            final java.util.concurrent.atomic.AtomicBoolean foundWinner = new java.util.concurrent.atomic.AtomicBoolean(false);

            CompletionService<JSONObject> tcpCs = new ExecutorCompletionService<JSONObject>(sTcpPool);
            List<Future<JSONObject>> tcpFutures = new ArrayList<Future<JSONObject>>(toCheck.size());

            for (final JSONObject item : toCheck) {
                tcpFutures.add(tcpCs.submit(new Callable<JSONObject>() {
                    @Override
                    public JSONObject call() {
                        if (foundWinner.get()) return null;
                        try {
                            String type = item.optString("type", "MTProto");
                            String server = item.optString("server", "");
                            int port = item.optInt("port", 0);
                            if (port <= 0 && "WebProxy".equalsIgnoreCase(type)) port = 443;
                            if (server.isEmpty() || port <= 0) return null;

                            int tcpPing = pyCheckProxy(type, server, port, tcpTimeout);
                            if (tcpPing < 0) return null;

                            String link = item.optString("link", "");
                            if (link.isEmpty()) link = item.optString("url", "");
                            ProxySettings ps = parseProxySettingsFromLink(link);
                            if (ps == null || !ps.isValid()) return null;

                            return item;
                        } catch (Throwable ignored) {}
                        return null;
                    }
                }));
            }

            CompletionService<JSONObject> realCs = new ExecutorCompletionService<JSONObject>(sRealPool);
            List<Future<JSONObject>> realFutures = new ArrayList<Future<JSONObject>>();
            int submittedReal = 0;
            JSONObject winner = null;

            try {
                for (int i = 0; i < toCheck.size(); i++) {
                    if (foundWinner.get()) break;
                    try {
                        Future<JSONObject> tf = tcpCs.take();
                        final JSONObject passed = tf.get();
                        if (passed != null) {
                            submittedReal++;
                            realFutures.add(realCs.submit(new Callable<JSONObject>() {
                                @Override
                                public JSONObject call() {
                                    if (foundWinner.get()) return null;
                                    try {
                                        String link = passed.optString("link", "");
                                        if (link.isEmpty()) link = passed.optString("url", "");
                                        ProxySettings ps = parseProxySettingsFromLink(link);
                                        if (ps == null || !ps.isValid()) return null;
                                        int realPing = checkProxyReal(ps, effTimeout);
                                        if (realPing < 0) return null;
                                        if (foundWinner.compareAndSet(false, true)) {
                                            JSONObject res = new JSONObject(passed.toString());
                                            res.put("ping", realPing);
                                            return res;
                                        }
                                    } catch (Throwable ignored) {}
                                    return null;
                                }
                            }));
                            Future<JSONObject> ready;
                            while ((ready = realCs.poll()) != null) {
                                JSONObject r = ready.get();
                                if (r != null) {
                                    winner = r;
                                    break;
                                }
                                submittedReal--;
                            }
                            if (winner != null) break;
                        }
                    } catch (Throwable ignored) {}
                }
                while (winner == null && submittedReal > 0) {
                    try {
                        Future<JSONObject> rf = realCs.take();
                        submittedReal--;
                        JSONObject r = rf.get();
                        if (r != null) {
                            winner = r;
                            break;
                        }
                    } catch (Throwable ignored) {
                        submittedReal--;
                    }
                }
            } finally {
                foundWinner.set(true);
                for (Future<JSONObject> f : tcpFutures) {
                    try { if (!f.isDone()) f.cancel(true); } catch (Throwable ignored) {}
                }
                for (Future<JSONObject> f : realFutures) {
                    try { if (!f.isDone()) f.cancel(true); } catch (Throwable ignored) {}
                }
            }

            return winner != null ? winner.toString() : "";
        } catch (Throwable t) {
            Log.e(TAG, "pyBatchCheckFirstAlive error", t);
            return "";
        }
    }

    public static String pyBatchCheckFirstAlive(String jsonProxies, long timeoutMs, boolean skipAdded) {
        return pyBatchCheckFirstAlive(jsonProxies, (int) timeoutMs, skipAdded);
    }

    public static String pyExportProxies() {
        try {
            ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.isEmpty()) return "[]";
            JSONArray arr = new JSONArray();
            Method buildShareLinkM = null;
            try {
                Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
                buildShareLinkM = ProxyController.class.getMethod("buildShareLink", piClass);
            } catch (Throwable ignored) {}

            Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            Field settingsF = piClass.getField("settings");

            for (int i = 0; i < list.size(); i++) {
                Object pi = list.get(i);
                if (pi == null) continue;
                try {
                    ProxySettings ps = (ProxySettings) settingsF.get(pi);
                    if (ps == null) continue;
                    JSONObject obj = new JSONObject();
                    String typeName = "MTProto";
                    if (ps.getType() == ProxySettings.Type.WEB) {
                        typeName = "WebProxy";
                    } else if (ps.getType() == ProxySettings.Type.SOCKS5) {
                        typeName = "SOCKS5";
                    }
                    obj.put("type", typeName);
                    obj.put("server", ps.getAddress() != null ? ps.getAddress() : "");
                    obj.put("port", ps.getPort() > 0 ? ps.getPort() : 443);
                    obj.put("secret", ps.getSecret() != null ? ps.getSecret() : "");
                    obj.put("user", ps.getUser() != null ? ps.getUser() : "");
                    obj.put("pass", ps.getPassword() != null ? ps.getPassword() : "");
                    String link = null;
                    if (buildShareLinkM != null) {
                        try {
                            link = (String) buildShareLinkM.invoke(pc, pi);
                        } catch (Throwable ignored) {}
                    }
                    if (link == null || link.isEmpty()) {
                        link = ps.getLink();
                    }
                    if ((link == null || link.isEmpty()) && ps.getType() == ProxySettings.Type.WEB) {
                        link = "https://t.me/webproxy?server=" + ps.getAddress() + "&secret=" + ps.getSecret();
                    }
                    obj.put("link", link != null ? link : "");
                    arr.put(obj);
                } catch (Throwable ignored) {}
            }
            return arr.toString();
        } catch (Throwable t) {
            Log.e(TAG, "pyExportProxies error", t);
            return "[]";
        }
    }

    public interface ForumTopicsCallback {
        void onTopics(String jsonTopics);
    }

    public static void pyGetForumTopics(final long chatId, final ForumTopicsCallback callback) {
        AndroidUtilities.runOnUIThread(new Runnable() {
            @Override
            public void run() {
                try {
                    int account = UserConfig.selectedAccount;
                    org.telegram.messenger.MessagesController mc = org.telegram.messenger.MessagesController.getInstance(account);
                    final long cId = chatId < 0 ? -chatId : chatId;
                    org.telegram.messenger.TopicsController tc = mc.getTopicsController();
                    ArrayList<?> list = tc != null ? tc.getTopics(cId) : null;
                    if (list != null && !list.isEmpty()) {
                        if (callback != null) callback.onTopics(serializeForumTopics(list));
                        return;
                    }
                    if (tc != null) {
                        try {
                            tc.loadTopics(cId);
                        } catch (Throwable ignored) {}
                    }

                    try {
                        Class<?> reqCls = null;
                        for (String cn : new String[]{"org.telegram.tlgen.TLMethod_messages_getForumTopics", "org.telegram.tgnet.tl.TL_forum$TL_messages_getForumTopics", "org.telegram.tgnet.TLRPC$TL_messages_getForumTopics"}) {
                            try { reqCls = Class.forName(cn); break; } catch (Throwable ignored) {}
                        }
                        if (reqCls != null) {
                            Object req = reqCls.newInstance();
                            Field peerF = reqCls.getField("peer");
                            peerF.set(req, getInputPeerCompat(mc, -cId));
                            try {
                                Field limF = reqCls.getField("limit");
                                limF.setInt(req, 100);
                            } catch (Throwable ignored) {}

                            Class<?> reqDelCls = org.telegram.tgnet.RequestDelegate.class;
                            Object reqDelegate = java.lang.reflect.Proxy.newProxyInstance(
                                reqDelCls.getClassLoader(),
                                new Class<?>[]{reqDelCls},
                                new java.lang.reflect.InvocationHandler() {
                                    @Override
                                    public Object invoke(Object proxy, Method method, Object[] args) throws Throwable {
                                        if ("run".equals(method.getName()) && args != null && args.length >= 1) {
                                            final Object response = args[0];
                                            AndroidUtilities.runOnUIThread(new Runnable() {
                                                @Override
                                                public void run() {
                                                    try {
                                                        if (response != null) {
                                                            Field tF = response.getClass().getField("topics");
                                                            ArrayList<?> tList = (ArrayList<?>) tF.get(response);
                                                            if (tList != null && !tList.isEmpty()) {
                                                                if (callback != null) callback.onTopics(serializeForumTopics(tList));
                                                                return;
                                                            }
                                                        }
                                                    } catch (Throwable t) {
                                                        Log.e(TAG, "sendRequest getForumTopics error", t);
                                                    }
                                                    try {
                                                        org.telegram.messenger.TopicsController tc2 = org.telegram.messenger.MessagesController.getInstance(UserConfig.selectedAccount).getTopicsController();
                                                        ArrayList<?> l2 = tc2 != null ? tc2.getTopics(cId) : null;
                                                        if (callback != null) callback.onTopics(serializeForumTopics(l2));
                                                    } catch (Throwable ignored) {
                                                        if (callback != null) callback.onTopics("[]");
                                                    }
                                                }
                                            });
                                        }
                                        return null;
                                    }
                                }
                            );
                            try {
                                ConnectionsManager cm = ConnectionsManager.getInstance(account);
                                Method sr = null;
                                for (Method m : cm.getClass().getMethods()) {
                                    if ("sendRequest".equals(m.getName()) && m.getParameterTypes().length == 2
                                            && m.getParameterTypes()[1].getName().equals("org.telegram.tgnet.RequestDelegate")) {
                                        sr = m;
                                        break;
                                    }
                                }
                                if (sr != null) {
                                    sr.invoke(cm, req, reqDelegate);
                                }
                            } catch (Throwable invokeErr) {
                                Log.e(TAG, "sendRequest invoke error", invokeErr);
                            }
                            return;
                        }
                    } catch (Throwable t) {
                        Log.e(TAG, "getForumTopics sendRequest error", t);
                    }

                    AndroidUtilities.runOnUIThread(new Runnable() {
                        @Override
                        public void run() {
                            try {
                                org.telegram.messenger.TopicsController tc2 = org.telegram.messenger.MessagesController.getInstance(UserConfig.selectedAccount).getTopicsController();
                                ArrayList<?> l2 = tc2 != null ? tc2.getTopics(cId) : null;
                                if (callback != null) callback.onTopics(serializeForumTopics(l2));
                            } catch (Throwable ignored) {
                                if (callback != null) callback.onTopics("[]");
                            }
                        }
                    }, 400);
                } catch (Throwable t) {
                    Log.e(TAG, "pyGetForumTopics error", t);
                    if (callback != null) callback.onTopics("[]");
                }
            }
        });
    }

    private static String serializeForumTopics(ArrayList<?> topics) {
        JSONArray arr = new JSONArray();
        if (topics != null) {
            for (Object obj : topics) {
                if (obj == null) continue;
                try {
                    Field idF = obj.getClass().getField("id");
                    Field titleF = obj.getClass().getField("title");
                    int id = idF.getInt(obj);
                    String title = (String) titleF.get(obj);
                    JSONObject o = new JSONObject();
                    o.put("id", id);
                    o.put("title", title != null ? title : ("Topic #" + id));
                    arr.put(o);
                } catch (Throwable ignored) {}
            }
        }
        return arr.toString();
    }

    public static String pyRemoveDeadProxies(final int timeoutMs, final boolean safetyNoWipe, final String protectedKeysJson) {
        return pyRemoveDeadProxies(timeoutMs, safetyNoWipe, protectedKeysJson, false);
    }

    public static String pyRemoveDeadProxies(final int timeoutMs, final boolean safetyNoWipe, final String protectedKeysJson, final boolean dryRun) {
        try {
            final ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.isEmpty()) {
                JSONObject res = new JSONObject();
                res.put("deleted", 0);
                res.put("kept", 0);
                return res.toString();
            }

            final Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            final Field settingsF = piClass.getField("settings");
            Field af = null, cf = null, atf = null;
            try { af = piClass.getField("available"); } catch (Throwable ignored) {}
            try { cf = piClass.getField("checking"); } catch (Throwable ignored) {}
            try { atf = piClass.getField("availableCheckTime"); } catch (Throwable ignored) {}
            final Field availF = af;
            final Field checkingF = cf;
            final Field availTimeF = atf;

            Method curM = ProxyController.class.getMethod("getCurrentProxy");
            Object curPi = null;
            try { curPi = curM.invoke(pc); } catch (Throwable ignored) {}
            final Object currentActivePi = curPi;
            boolean proxyActive = false;
            try { proxyActive = SharedConfig.isProxyEnabled(); } catch (Throwable ignored) {}
            final boolean isProxyEnabledNow = proxyActive;
            int connSt = -1;
            try { connSt = ConnectionsManager.getInstance(UserConfig.selectedAccount).getConnectionState(); } catch (Throwable ignored) {}
            final boolean isTgConnected = (connSt == ConnectionsManager.ConnectionStateConnected || connSt == 5);

            final java.util.HashSet<String> protectedKeys = new java.util.HashSet<String>();
            if (protectedKeysJson != null && !protectedKeysJson.trim().isEmpty()) {
                try {
                    JSONArray arr = new JSONArray(protectedKeysJson);
                    for (int k = 0; k < arr.length(); k++) {
                        String s = arr.optString(k, "").trim().toLowerCase();
                        if (!s.isEmpty()) protectedKeys.add(s);
                    }
                } catch (Throwable ignored) {}
            }

            final ArrayList<Object> snapshot = new ArrayList<Object>(list);
            List<Future<Integer>> futures = new ArrayList<Future<Integer>>();
            final int effectiveTimeout = Math.max(3000, timeoutMs);
            final long nowElapsed = SystemClock.elapsedRealtime();

            // Return codes: 1 = keep (alive/protected), 0 = dead after TCP/native check, -1 = failed at TCP stage
            for (final Object pi : snapshot) {
                futures.add(sTcpPool.submit(new Callable<Integer>() {
                    @Override
                    public Integer call() {
                        try {
                            if (pi == null) return 0;
                            if (pi == currentActivePi && isProxyEnabledNow && (safetyNoWipe || isTgConnected)) {
                                return 1;
                            }

                            ProxySettings ps = (ProxySettings) settingsF.get(pi);
                            if (ps == null || !ps.isValid()) return 0;

                            String key1 = (ps.getAddress() + ":" + ps.getPort()).toLowerCase();
                            String key2 = ps.getAddress().toLowerCase();
                            if (protectedKeys.contains(key1) || protectedKeys.contains(key2)) {
                                return 1;
                            }

                            // Always verify against current network instead of trusting Telegram's cached dead status,
                            // because toggling VPN off/on makes previous available=false flags stale.
                            String type = ps.getType() == ProxySettings.Type.WEB ? "WebProxy" : (ps.getType() == ProxySettings.Type.SOCKS5 ? "SOCKS5" : "MTProto");
                            int port = ps.getPort() > 0 ? ps.getPort() : 443;
                            int ping = pyCheckProxy(type, ps.getAddress(), port, Math.min(effectiveTimeout, 2500));
                            if (ping < 0) return -1;
                            int realPing = checkProxyReal(ps, effectiveTimeout);
                            return realPing >= 0 ? 1 : 0;
                        } catch (Throwable ignored) {
                            return 0;
                        }
                    }
                }));
            }

            int aliveCount = 0;
            int tcpFailedCount = 0;
            int[] states = new int[snapshot.size()];
            for (int i = 0; i < snapshot.size(); i++) {
                int st = 0;
                try {
                    st = futures.get(i).get();
                } catch (Throwable ignored) {}
                states[i] = st;
                if (st > 0) aliveCount++;
                else if (st < 0) tcpFailedCount++;
            }

            if (safetyNoWipe && snapshot.size() >= 3) {
                boolean offline = (connSt == ConnectionsManager.ConnectionStateWaitingForNetwork) || (tcpFailedCount == snapshot.size());
                if (offline) {
                    JSONObject res = new JSONObject();
                    res.put("deleted", 0);
                    res.put("kept", snapshot.size());
                    res.put("aborted", true);
                    res.put("reason", "no_network");
                    return res.toString();
                }
            }

            final java.util.ArrayList<Object> toDelete = new java.util.ArrayList<Object>();
            final JSONArray aliveKeys = new JSONArray();
            final JSONArray deadKeys = new JSONArray();
            final JSONArray deadLinks = new JSONArray();
            int kept = 0;
            for (int i = 0; i < snapshot.size(); i++) {
                Object pi = snapshot.get(i);
                if (pi == null) continue;
                String pKey = "";
                String pLink = "";
                try {
                    ProxySettings ps = (ProxySettings) settingsF.get(pi);
                    if (ps != null && ps.isValid()) {
                        pKey = (ps.getAddress() + ":" + ps.getPort()).toLowerCase();
                        pLink = ps.getLink() != null ? ps.getLink() : "";
                    }
                } catch (Throwable ignored) {}
                if (states[i] > 0) {
                    kept++;
                    if (!pKey.isEmpty()) aliveKeys.put(pKey);
                } else {
                    toDelete.add(pi);
                    if (!pKey.isEmpty()) deadKeys.put(pKey);
                    if (!pLink.isEmpty()) deadLinks.put(pLink);
                }
            }

            final int[] deletedCount = new int[]{0};
            if (!dryRun && !toDelete.isEmpty()) {
                runOnUiSync(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Method delM = null;
                            try {
                                delM = ProxyController.class.getMethod("deleteProxy", piClass);
                            } catch (Throwable ignored) {}
                            ArrayList<?> internalList = null;
                            try {
                                Field f = ProxyController.class.getDeclaredField("proxyList");
                                f.setAccessible(true);
                                internalList = (ArrayList<?>) f.get(pc);
                            } catch (Throwable ignored) {}

                            for (int i = 0; i < toDelete.size(); i++) {
                                Object pi = toDelete.get(i);
                                boolean removed = false;
                                if (delM != null) {
                                    try {
                                        delM.invoke(pc, pi);
                                        removed = true;
                                    } catch (Throwable ignored) {}
                                }
                                if (!removed && internalList != null) {
                                    try {
                                        if (internalList.remove(pi)) removed = true;
                                    } catch (Throwable ignored) {}
                                }
                                if (removed) deletedCount[0]++;
                            }
                            try {
                                Method syncM = ProxyController.class.getDeclaredMethod("syncProxyList");
                                syncM.setAccessible(true);
                                syncM.invoke(pc);
                            } catch (Throwable ignored) {}
                            pc.saveProxyList();
                            try {
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                            } catch (Throwable ignored) {}
                        } catch (Throwable t) {
                            Log.e(TAG, "pyRemoveDeadProxies UI delete error", t);
                        }
                    }
                }, 10000L);
            }
            JSONObject res = new JSONObject();
            res.put("deleted", deletedCount[0]);
            res.put("kept", kept);
            res.put("aliveKeys", aliveKeys);
            res.put("deadKeys", deadKeys);
            res.put("deadLinks", deadLinks);
            res.put("dryRun", dryRun);
            return res.toString();
        } catch (Throwable t) {
            Log.e(TAG, "pyRemoveDeadProxies error", t);
            return "{\"error\":\"" + t.getMessage() + "\"}";
        }
    }

    public static String pyRemoveDeadProxies(final int timeoutMs, final boolean safetyNoWipe) {
        return pyRemoveDeadProxies(timeoutMs, safetyNoWipe, null);
    }

    public static String pyRemoveDeadProxies(final int timeoutMs) {
        return pyRemoveDeadProxies(timeoutMs, false, null);
    }

    public static String pyRemoveDeadProxies(final long timeoutMs) {
        return pyRemoveDeadProxies((int) timeoutMs, false, null);
    }

    public static String pyRemoveDeadProxies(final long timeoutMs, final boolean safetyNoWipe) {
        return pyRemoveDeadProxies((int) timeoutMs, safetyNoWipe, null);
    }

    public static String pyRemoveDeadProxies(final long timeoutMs, final boolean safetyNoWipe, final String protectedKeysJson) {
        return pyRemoveDeadProxies((int) timeoutMs, safetyNoWipe, protectedKeysJson, false);
    }

    public static String pyRemoveDeadProxies(final long timeoutMs, final boolean safetyNoWipe, final String protectedKeysJson, final boolean dryRun) {
        return pyRemoveDeadProxies((int) timeoutMs, safetyNoWipe, protectedKeysJson, dryRun);
    }

    public static String pyKeepTopProxies(final int keepCount, final int timeoutMs) {
        try {
            final ProxyController pc = ProxyController.getInstance();
            ArrayList<?> list = pc.getProxyList();
            if (list == null || list.isEmpty()) {
                JSONObject res = new JSONObject();
                res.put("deleted", 0);
                res.put("kept", 0);
                return res.toString();
            }

            Method curM = ProxyController.class.getMethod("getCurrentProxy");
            Object curPi = null;
            try { curPi = curM.invoke(pc); } catch (Throwable ignored) {}
            final Object currentActivePi = curPi;

            final ArrayList<Object> snapshot = new ArrayList<Object>(list);
            final Class<?> piClass = Class.forName("org.telegram.messenger.SharedConfig$ProxyInfo");
            final Field settingsF = piClass.getField("settings");
            final Field availF = piClass.getField("available");
            final Field availTimeF = piClass.getField("availableCheckTime");
            final Field pingF = piClass.getField("ping");
            final int effectiveTimeout = Math.max(3500, timeoutMs);
            final long nowElapsed = SystemClock.elapsedRealtime();

            final class TestedProxy {
                Object pi;
                int ping;
                TestedProxy(Object p, int ping) { this.pi = p; this.ping = ping; }
            }

            List<Future<TestedProxy>> futures = new ArrayList<Future<TestedProxy>>();
            for (final Object pi : snapshot) {
                futures.add(sTcpPool.submit(new Callable<TestedProxy>() {
                    @Override
                    public TestedProxy call() {
                        try {
                            if (pi == null) return new TestedProxy(null, -1);
                            if (pi == currentActivePi) return new TestedProxy(pi, 1);

                            ProxySettings ps = (ProxySettings) settingsF.get(pi);
                            if (ps == null || !ps.isValid()) return new TestedProxy(pi, -1);

                            try {
                                boolean av = availF.getBoolean(pi);
                                long avTime = availTimeF.getLong(pi);
                                long p = pingF.getLong(pi);
                                if (av && avTime > 0 && (nowElapsed - avTime < 20000L)) {
                                    return new TestedProxy(pi, (int) Math.max(1, p));
                                }
                            } catch (Throwable ignored) {}

                            String type = ps.getType() == ProxySettings.Type.WEB ? "WebProxy" : (ps.getType() == ProxySettings.Type.SOCKS5 ? "SOCKS5" : "MTProto");
                            int port = ps.getPort() > 0 ? ps.getPort() : 443;
                            int ping = pyCheckProxy(type, ps.getAddress(), port, Math.min(effectiveTimeout, 2000));
                            if (ping < 0) return new TestedProxy(pi, -1);
                            int realPing = checkProxyReal(ps, effectiveTimeout);
                            return new TestedProxy(pi, realPing);
                        } catch (Throwable ignored) {
                            return new TestedProxy(pi, -1);
                        }
                    }
                }));
            }

            List<TestedProxy> aliveList = new ArrayList<TestedProxy>();
            final List<Object> toDelete = new ArrayList<Object>();
            for (Future<TestedProxy> f : futures) {
                try {
                    TestedProxy tp = f.get();
                    if (tp != null && tp.pi != null && tp.ping >= 0) {
                        aliveList.add(tp);
                    } else if (tp != null && tp.pi != null && tp.pi != currentActivePi) {
                        toDelete.add(tp.pi);
                    }
                } catch (Throwable ignored) {}
            }

            Collections.sort(aliveList, new Comparator<TestedProxy>() {
                @Override
                public int compare(TestedProxy a, TestedProxy b) {
                    return Integer.compare(a.ping, b.ping);
                }
            });

            if (aliveList.isEmpty() && snapshot.size() > 1) {
                JSONObject res = new JSONObject();
                res.put("deleted", 0);
                res.put("kept", snapshot.size());
                res.put("aborted", true);
                return res.toString();
            }

            int kept = 0;
            for (int i = 0; i < aliveList.size(); i++) {
                TestedProxy tp = aliveList.get(i);
                if (i < keepCount || tp.pi == currentActivePi) {
                    kept++;
                } else {
                    toDelete.add(tp.pi);
                }
            }

            final int[] deletedCount = new int[]{0};
            if (!toDelete.isEmpty()) {
                final CountDownLatch delLatch = new CountDownLatch(1);
                AndroidUtilities.runOnUIThread(new Runnable() {
                    @Override
                    public void run() {
                        try {
                            Method delM = ProxyController.class.getMethod("deleteProxy", piClass);
                            for (int i = 0; i < toDelete.size(); i++) {
                                Object d = toDelete.get(i);
                                if (d == null || d == currentActivePi) continue;
                                try {
                                    delM.invoke(pc, d);
                                    deletedCount[0]++;
                                } catch (Throwable ignored) {}
                            }
                            try {
                                Method syncM = ProxyController.class.getDeclaredMethod("syncProxyList");
                                syncM.setAccessible(true);
                                syncM.invoke(pc);
                            } catch (Throwable ignored) {}
                            pc.saveProxyList();
                            try {
                                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.proxySettingsChanged);
                            } catch (Throwable ignored) {}
                        } catch (Throwable t) {
                            Log.e(TAG, "pyKeepTopProxies UI delete error", t);
                        } finally {
                            delLatch.countDown();
                        }
                    }
                });
                delLatch.await(10000L, TimeUnit.MILLISECONDS);
            }
            JSONObject res = new JSONObject();
            res.put("deleted", deletedCount[0]);
            res.put("kept", kept);
            return res.toString();
        } catch (Throwable t) {
            Log.e(TAG, "pyKeepTopProxies error", t);
            return "{\"error\":\"" + t.getMessage() + "\"}";
        }
    }

    public static String pyKeepTopProxies(final long keepCount, final long timeoutMs) {
        return pyKeepTopProxies((int) keepCount, (int) timeoutMs);
    }

    public static String pyKeepTopProxies(final int keepCount, final long timeoutMs) {
        return pyKeepTopProxies(keepCount, (int) timeoutMs);
    }
}
