package com.camelcast.client;

import android.app.Activity;
import android.app.AlertDialog;
import android.graphics.Bitmap;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;
import org.json.JSONObject;

/**
 * MainActivity for 骆驼投屏 (Camel Cast) Android client.
 * Auto-discovers and auto-connects to the LAN PC server with zero manual setup.
 */
public class MainActivity extends Activity {
    private final Handler uiHandler = new Handler(Looper.getMainLooper());

    private VideoView videoView;
    private LinearLayout waitingOverlay;
    private TextView waitingTitle;
    private TextView waitingSub;
    private LinearLayout controlBar;
    private TextView statusText;
    private Button btnMode;
    private Button btnAudio;
    private Button btnScale;
    private Button btnZoomReset;
    private TextView zoomBadge;

    private DiscoveryClient discoveryClient;
    private CastClient castClient;

    private volatile boolean isConnected = false;
    private volatile boolean isConnecting = false;
    private String currentMode = "mirror";
    private int monitorCount = 1;
    private boolean userPausedAuto = false;

    private final Runnable hideZoomBadgeRunnable = () -> {
        if (zoomBadge != null) {
            zoomBadge.setVisibility(View.GONE);
        }
    };

    private final Runnable hideControlsRunnable = () -> {
        if (isConnected && controlBar != null) {
            controlBar.setVisibility(View.GONE);
        }
    };

    private final Runnable reconnectRunnable = this::startAutoDiscovery;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        hideSystemUI();

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#0F172A"));

        // Video layer (supports pinch-to-zoom, pan, double-tap zoom, single-tap controls)
        videoView = new VideoView(this);
        videoView.setOnSingleTapListener(this::toggleControls);
        videoView.setOnZoomChangeListener(zoom -> uiHandler.post(() -> {
            if (zoomBadge != null) {
                if (zoom > 1.02f) {
                    zoomBadge.setText(String.format("%.1f× 缩放", zoom));
                    zoomBadge.setVisibility(View.VISIBLE);
                    uiHandler.removeCallbacks(hideZoomBadgeRunnable);
                    uiHandler.postDelayed(hideZoomBadgeRunnable, 1500);
                } else {
                    zoomBadge.setVisibility(View.GONE);
                }
            }
            if (btnZoomReset != null) {
                btnZoomReset.setText(zoom > 1.02f ? String.format("还原(%.1f×)", zoom) : "还原缩放");
            }
        }));
        root.addView(videoView, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));

        // Transient zoom indicator badge
        zoomBadge = new TextView(this);
        zoomBadge.setTextColor(Color.parseColor("#FDE68A"));
        zoomBadge.setBackgroundColor(Color.parseColor("#B30F172A"));
        zoomBadge.setTextSize(14);
        zoomBadge.setPadding(dp(12), dp(6), dp(12), dp(6));
        zoomBadge.setVisibility(View.GONE);
        FrameLayout.LayoutParams badgeParams = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.TOP | Gravity.END
        );
        badgeParams.topMargin = dp(16);
        badgeParams.rightMargin = dp(16);
        root.addView(zoomBadge, badgeParams);

        // Waiting / auto-searching overlay
        waitingOverlay = buildWaitingOverlay();
        root.addView(waitingOverlay, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
        ));

        // Bottom control bar (shown on tap / D-pad menu)
        controlBar = buildControlBar();
        FrameLayout.LayoutParams barParams = new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT,
                Gravity.BOTTOM
        );
        root.addView(controlBar, barParams);
        controlBar.setVisibility(View.GONE);

        setContentView(root);
    }

    private LinearLayout buildWaitingOverlay() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        layout.setBackgroundColor(Color.parseColor("#E60F172A"));
        int pad = dp(32);
        layout.setPadding(pad, pad, pad, pad);

        TextView brand = new TextView(this);
        brand.setText("🐪 骆驼投屏 v" + ApkUpdater.getLocalVersionName(this));
        brand.setTextColor(Color.parseColor("#F59E0B"));
        brand.setTextSize(34);
        brand.setTypeface(null, Typeface.BOLD);
        brand.setGravity(Gravity.CENTER);
        layout.addView(brand);

        ProgressBar spinner = new ProgressBar(this);
        LinearLayout.LayoutParams spParams = new LinearLayout.LayoutParams(dp(44), dp(44));
        spParams.topMargin = dp(20);
        spParams.bottomMargin = dp(16);
        layout.addView(spinner, spParams);

        waitingTitle = new TextView(this);
        waitingTitle.setText("正在自动搜索局域网内的电脑服务器...");
        waitingTitle.setTextColor(Color.parseColor("#F8FAFC"));
        waitingTitle.setTextSize(18);
        waitingTitle.setGravity(Gravity.CENTER);
        layout.addView(waitingTitle);

        waitingSub = new TextView(this);
        waitingSub.setText("请确保本设备与电脑连接同一 Wi-Fi / 局域网，并已打开「骆驼投屏」电脑端");
        waitingSub.setTextColor(Color.parseColor("#94A3B8"));
        waitingSub.setTextSize(13);
        waitingSub.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams subParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        subParams.topMargin = dp(8);
        layout.addView(waitingSub, subParams);

        Button manualBtn = makeButton("手动输入电脑 IP");
        LinearLayout.LayoutParams btnParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        btnParams.topMargin = dp(22);
        manualBtn.setOnClickListener(v -> showManualIpDialog());
        layout.addView(manualBtn, btnParams);

        return layout;
    }

    private LinearLayout buildControlBar() {
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.VERTICAL);
        bar.setBackgroundColor(Color.parseColor("#E00F172A"));
        bar.setPadding(dp(12), dp(8), dp(12), dp(10));

        statusText = new TextView(this);
        statusText.setTextColor(Color.parseColor("#E2E8F0"));
        statusText.setTextSize(12);
        statusText.setSingleLine(true);
        statusText.setText("已连接 · v" + ApkUpdater.getLocalVersionName(this));
        LinearLayout.LayoutParams stParams = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        stParams.bottomMargin = dp(6);
        bar.addView(statusText, stParams);

        HorizontalScrollView scroll = new HorizontalScrollView(this);
        scroll.setHorizontalScrollBarEnabled(false);

        LinearLayout btnRow = new LinearLayout(this);
        btnRow.setOrientation(LinearLayout.HORIZONTAL);
        btnRow.setGravity(Gravity.CENTER_VERTICAL);

        btnMode = makeButton("切换副屏");
        btnMode.setOnClickListener(v -> toggleMode());
        btnRow.addView(btnMode);

        btnAudio = makeButton("声音: 开");
        btnAudio.setOnClickListener(v -> toggleAudio());
        btnRow.addView(btnAudio, marginLeftParams(8));

        btnScale = makeButton("比例: 适配");
        btnScale.setOnClickListener(v -> toggleScale());
        btnRow.addView(btnScale, marginLeftParams(8));

        btnZoomReset = makeButton("还原缩放");
        btnZoomReset.setOnClickListener(v -> {
            videoView.resetZoom();
            scheduleHideControls();
        });
        btnRow.addView(btnZoomReset, marginLeftParams(8));

        Button btnCheckUpdate = makeButton("检查更新");
        btnCheckUpdate.setOnClickListener(v -> checkUpdateManually());
        btnRow.addView(btnCheckUpdate, marginLeftParams(8));

        Button btnIp = makeButton("手动IP");
        btnIp.setOnClickListener(v -> showManualIpDialog());
        btnRow.addView(btnIp, marginLeftParams(8));

        Button btnReconnect = makeButton("重新连接");
        btnReconnect.setOnClickListener(v -> {
            userPausedAuto = false;
            disconnectCurrent();
            startAutoDiscovery();
        });
        btnRow.addView(btnReconnect, marginLeftParams(8));

        scroll.addView(btnRow);
        bar.addView(scroll, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        return bar;
    }

    private Button makeButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(Color.parseColor("#F8FAFC"));
        b.setTextSize(12);
        b.setBackgroundResource(R.drawable.btn_bg);
        b.setPadding(dp(14), dp(8), dp(14), dp(8));
        b.setFocusable(true);
        return b;
    }

    private LinearLayout.LayoutParams marginLeftParams(int dpMargin) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.leftMargin = dp(dpMargin);
        return lp;
    }

    @Override
    protected void onResume() {
        super.onResume();
        hideSystemUI();
        if (!isConnected && !isConnecting && !userPausedAuto) {
            startAutoDiscovery();
        }
    }

    @Override
    protected void onPause() {
        super.onPause();
        stopAutoDiscovery();
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        uiHandler.removeCallbacksAndMessages(null);
        stopAutoDiscovery();
        disconnectCurrent();
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_DPAD_CENTER
                || keyCode == KeyEvent.KEYCODE_ENTER
                || keyCode == KeyEvent.KEYCODE_MENU) {
            if (isConnected) {
                toggleControls();
                return true;
            }
        } else if (keyCode == KeyEvent.KEYCODE_BACK) {
            if (controlBar.getVisibility() == View.VISIBLE) {
                controlBar.setVisibility(View.GONE);
                return true;
            }
        }
        return super.onKeyDown(keyCode, event);
    }

    private void hideSystemUI() {
        View decor = getWindow().getDecorView();
        decor.setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY
                        | View.SYSTEM_UI_FLAG_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                        | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
                        | View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        );
    }

    private void toggleControls() {
        if (!isConnected) return;
        if (controlBar.getVisibility() == View.VISIBLE) {
            controlBar.setVisibility(View.GONE);
            uiHandler.removeCallbacks(hideControlsRunnable);
        } else {
            controlBar.setVisibility(View.VISIBLE);
            btnMode.requestFocus();
            scheduleHideControls();
        }
    }

    private void scheduleHideControls() {
        uiHandler.removeCallbacks(hideControlsRunnable);
        uiHandler.postDelayed(hideControlsRunnable, 6000);
    }

    private void startAutoDiscovery() {
        uiHandler.removeCallbacks(reconnectRunnable);
        if (isConnected || isConnecting) return;

        waitingOverlay.setVisibility(View.VISIBLE);
        waitingTitle.setText("正在自动搜索局域网内的电脑服务器...");
        waitingSub.setText("请确保本设备与电脑连接同一 Wi-Fi / 局域网，并已打开「骆驼投屏」电脑端");

        if (discoveryClient == null) {
            discoveryClient = new DiscoveryClient(this, server -> uiHandler.post(() -> {
                if (!isConnected && !isConnecting && !userPausedAuto) {
                    connectToServer(server);
                }
            }));
        }
        discoveryClient.start();
    }

    private void stopAutoDiscovery() {
        if (discoveryClient != null) {
            discoveryClient.stop();
        }
    }

    private void connectToServer(Protocol.ServerInfo server) {
        if (isConnecting) return;
        isConnecting = true;
        stopAutoDiscovery();
        disconnectCurrent();

        waitingOverlay.setVisibility(View.VISIBLE);
        waitingTitle.setText("发现电脑：" + server.name);
        waitingSub.setText("正在自动连接 " + server.ip + " 并开启实时画面与声音...");

        castClient = new CastClient(server, new CastClient.Listener() {
            @Override
            public void onConnected(Protocol.ServerInfo s) {
                uiHandler.post(() -> {
                    isConnected = true;
                    isConnecting = false;
                    waitingOverlay.setVisibility(View.GONE);
                    statusText.setText("已连接: " + s.name + " (" + s.ip + ")");
                    hideSystemUI();
                });
            }

            @Override
            public void onVideoFrame(Bitmap bitmap, int width, int height) {
                videoView.drawBitmap(bitmap);
            }

            @Override
            public void onStatusUpdate(String mode, int count, boolean audioEnabled, float serverFps) {
                uiHandler.post(() -> {
                    currentMode = mode;
                    monitorCount = count;
                    btnMode.setText("extend".equals(mode) ? "当前:副屏 (切主屏)" : "当前:主屏 (切副屏)");
                    if (castClient != null) {
                        statusText.setText(
                                castClient.getServer().name
                                        + " · " + ("extend".equals(mode) ? "副屏扩展" : "镜像主屏")
                                        + " · " + String.format("%.0f", serverFps) + " FPS"
                                        + " · v" + ApkUpdater.getLocalVersionName(MainActivity.this)
                        );
                    }
                });
            }

            @Override
            public void onApkUpdateInfo(int updatePort, int versionCode, String versionName,
                                        String apkFile, boolean apkExists, String changelog) {
                if (castClient == null) return;
                ApkUpdater.checkAndPrompt(
                        MainActivity.this,
                        castClient.getServer().ip,
                        updatePort,
                        versionCode,
                        versionName,
                        apkFile,
                        apkExists,
                        changelog,
                        false
                );
            }

            @Override
            public void onDisconnected(String reason) {
                uiHandler.post(() -> {
                    isConnected = false;
                    isConnecting = false;
                    controlBar.setVisibility(View.GONE);
                    waitingOverlay.setVisibility(View.VISIBLE);
                    waitingTitle.setText("连接已断开，正在准备重连...");
                    waitingSub.setText(reason);
                    if (!userPausedAuto) {
                        uiHandler.removeCallbacks(reconnectRunnable);
                        uiHandler.postDelayed(reconnectRunnable, 2000);
                    }
                });
            }
        });
        castClient.start();
    }

    private void disconnectCurrent() {
        if (castClient != null) {
            castClient.stop();
            castClient = null;
        }
        isConnected = false;
        isConnecting = false;
    }

    private void toggleMode() {
        if (castClient == null) return;
        String next = "extend".equals(currentMode) ? "mirror" : "extend";
        try {
            JSONObject cmd = new JSONObject();
            cmd.put("cmd", "set_mode");
            cmd.put("mode", next);
            castClient.sendCommand(cmd);
        } catch (Exception ignored) {}
        scheduleHideControls();
    }

    private void toggleAudio() {
        if (castClient == null) return;
        boolean nextMuted = !castClient.isAudioMuted();
        castClient.setAudioMuted(nextMuted);
        btnAudio.setText(nextMuted ? "声音: 关" : "声音: 开");
        scheduleHideControls();
    }

    private void toggleScale() {
        boolean nextFill = !videoView.isStretchFill();
        videoView.setStretchFill(nextFill);
        btnScale.setText(nextFill ? "比例: 铺满" : "比例: 适配");
        scheduleHideControls();
    }

    private void checkUpdateManually() {
        if (castClient == null) {
            Toast.makeText(this, "请先连接电脑服务器", Toast.LENGTH_SHORT).show();
            return;
        }
        final String ip = castClient.getServer().ip;
        final int port = castClient.getServer().updatePort;
        scheduleHideControls();
        new Thread(() -> {
            java.net.HttpURLConnection conn = null;
            try {
                java.net.URL url = new java.net.URL("http://" + ip + ":" + port + "/version");
                conn = (java.net.HttpURLConnection) url.openConnection();
                conn.setConnectTimeout(4000);
                conn.setReadTimeout(4000);
                if (conn.getResponseCode() != java.net.HttpURLConnection.HTTP_OK) {
                    throw new Exception("HTTP " + conn.getResponseCode());
                }
                java.io.BufferedReader br = new java.io.BufferedReader(
                        new java.io.InputStreamReader(conn.getInputStream(), "UTF-8"));
                StringBuilder sb = new StringBuilder();
                String line;
                while ((line = br.readLine()) != null) sb.append(line);
                br.close();

                JSONObject obj = new JSONObject(sb.toString());
                int remoteCode = obj.optInt("version_code", 1);
                String remoteName = obj.optString("version_name", "1.0");
                int localCode = ApkUpdater.getLocalVersionCode(MainActivity.this);
                if (remoteCode > localCode) {
                    ApkUpdater.checkAndPrompt(
                            MainActivity.this,
                            ip,
                            obj.optInt("update_port", port),
                            remoteCode,
                            remoteName,
                            obj.optString("apk_file", "CamelCast.apk"),
                            obj.optBoolean("apk_exists", false),
                            obj.optString("changelog", ""),
                            true
                    );
                } else {
                    uiHandler.post(() -> Toast.makeText(
                            MainActivity.this,
                            "当前已是最新版本 v" + ApkUpdater.getLocalVersionName(MainActivity.this),
                            Toast.LENGTH_SHORT
                    ).show());
                }
            } catch (Exception e) {
                uiHandler.post(() -> Toast.makeText(
                        MainActivity.this,
                        "检查更新失败: " + e.getMessage(),
                        Toast.LENGTH_SHORT
                ).show());
            } finally {
                if (conn != null) conn.disconnect();
            }
        }, "CamelCheckUpdate").start();
    }

    private void showManualIpDialog() {
        final EditText input = new EditText(this);
        input.setHint("例如: 192.168.1.100");
        input.setSingleLine(true);

        new AlertDialog.Builder(this)
                .setTitle("手动连接电脑 IP")
                .setMessage("输入「骆驼投屏」电脑端显示的局域网 IP 地址：")
                .setView(input)
                .setPositiveButton("连接", (dialog, which) -> {
                    String ip = input.getText().toString().trim();
                    if (!ip.isEmpty()) {
                        userPausedAuto = false;
                        Protocol.ServerInfo manual = new Protocol.ServerInfo(
                                ip, ip, Protocol.TCP_VIDEO_PORT, Protocol.TCP_AUDIO_PORT,
                                Protocol.HTTP_UPDATE_PORT, "mirror", 1920, 1080, true
                        );
                        connectToServer(manual);
                    }
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }
}
