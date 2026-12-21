package com.camelcast.client;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.provider.Settings;
import android.widget.Toast;

import java.io.BufferedInputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/**
 * Handles version comparison, upgrade dialog, APK download, and launching the installer.
 */
public final class ApkUpdater {
    private static final Handler UI = new Handler(Looper.getMainLooper());
    private static boolean dialogShowing = false;
    private static int dismissedVersionCode = -1;

    private ApkUpdater() {}

    public static int getLocalVersionCode(Activity activity) {
        try {
            PackageInfo pi = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                return (int) pi.getLongVersionCode();
            }
            return pi.versionCode;
        } catch (Exception e) {
            return 1;
        }
    }

    public static String getLocalVersionName(Activity activity) {
        try {
            PackageInfo pi = activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0);
            return pi.versionName != null ? pi.versionName : "1.0";
        } catch (Exception e) {
            return "1.0";
        }
    }

    public static void checkAndPrompt(
            final Activity activity,
            final String serverIp,
            final int updatePort,
            final int remoteVersionCode,
            final String remoteVersionName,
            final String apkFileName,
            final boolean apkExists,
            final String changelog,
            final boolean forceShow
    ) {
        if (!apkExists || activity.isFinishing()) return;
        int localCode = getLocalVersionCode(activity);
        if (remoteVersionCode <= localCode) return;
        if (!forceShow && (dialogShowing || remoteVersionCode == dismissedVersionCode)) return;

        UI.post(() -> {
            if (activity.isFinishing() || dialogShowing) return;
            dialogShowing = true;

            String localName = getLocalVersionName(activity);
            StringBuilder msg = new StringBuilder();
            msg.append("当前版本: v").append(localName).append(" (").append(localCode).append(")\n");
            msg.append("最新版本: v").append(remoteVersionName).append(" (").append(remoteVersionCode).append(")\n");
            if (changelog != null && !changelog.trim().isEmpty()) {
                msg.append("\n更新内容:\n").append(changelog.trim());
            }

            new AlertDialog.Builder(activity)
                    .setTitle("发现新版本 · 骆驼投屏")
                    .setMessage(msg.toString())
                    .setCancelable(true)
                    .setOnDismissListener(d -> dialogShowing = false)
                    .setPositiveButton("立即升级", (d, w) ->
                            downloadAndInstall(activity, serverIp, updatePort, apkFileName, remoteVersionName))
                    .setNegativeButton("稍后再说", (d, w) -> dismissedVersionCode = remoteVersionCode)
                    .show();
        });
    }

    private static void downloadAndInstall(
            final Activity activity,
            final String serverIp,
            final int updatePort,
            final String apkFileName,
            final String remoteVersionName
    ) {
        final String safeFile = (apkFileName != null && apkFileName.endsWith(".apk"))
                ? apkFileName : "CamelCast.apk";
        final String urlStr = "http://" + serverIp + ":" + updatePort + "/" + safeFile;

        final ProgressDialog progress = new ProgressDialog(activity);
        progress.setTitle("正在下载更新 v" + remoteVersionName);
        progress.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        progress.setMax(100);
        progress.setProgress(0);
        progress.setCancelable(false);
        progress.show();

        new Thread(() -> {
            HttpURLConnection conn = null;
            File outFile = ApkFileProvider.getApkFile(activity, safeFile);
            try {
                URL url = new URL(urlStr);
                conn = (HttpURLConnection) url.openConnection();
                conn.setConnectTimeout(6000);
                conn.setReadTimeout(20000);
                conn.connect();

                if (conn.getResponseCode() != HttpURLConnection.HTTP_OK) {
                    throw new Exception("HTTP " + conn.getResponseCode());
                }

                long total = conn.getContentLength();
                long downloaded = 0;

                try (InputStream in = new BufferedInputStream(conn.getInputStream());
                     FileOutputStream out = new FileOutputStream(outFile)) {
                    byte[] buf = new byte[16 * 1024];
                    int n;
                    while ((n = in.read(buf)) != -1) {
                        out.write(buf, 0, n);
                        downloaded += n;
                        if (total > 0) {
                            final int pct = (int) Math.min(100, (downloaded * 100L) / total);
                            UI.post(() -> progress.setProgress(pct));
                        }
                    }
                    out.flush();
                }

                if (!outFile.exists() || outFile.length() < 1024) {
                    throw new Exception("安装包文件不完整");
                }

                UI.post(() -> {
                    progress.dismiss();
                    launchInstaller(activity, safeFile);
                });
            } catch (Exception e) {
                UI.post(() -> {
                    progress.dismiss();
                    Toast.makeText(activity, "下载升级失败: " + e.getMessage(), Toast.LENGTH_LONG).show();
                });
            } finally {
                if (conn != null) conn.disconnect();
            }
        }, "CamelApkDownload").start();
    }

    private static void launchInstaller(Activity activity, String apkFileName) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O
                    && !activity.getPackageManager().canRequestPackageInstalls()) {
                Toast.makeText(activity, "请允许「骆驼投屏」安装未知应用后再次点击升级", Toast.LENGTH_LONG).show();
                Intent permIntent = new Intent(
                        Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.parse("package:" + activity.getPackageName())
                );
                activity.startActivity(permIntent);
                return;
            }

            Uri contentUri = ApkFileProvider.getUriForApk(apkFileName);
            Intent intent = new Intent(Intent.ACTION_VIEW);
            intent.setDataAndType(contentUri, ApkFileProvider.APK_MIME);
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
            activity.startActivity(intent);
        } catch (Exception e) {
            Toast.makeText(activity, "无法打开安装器: " + e.getMessage(), Toast.LENGTH_LONG).show();
        }
    }
}
