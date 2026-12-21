package com.camelcast.client;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/**
 * Lightweight zero-dependency ContentProvider to share the downloaded OTA APK
 * with the Android system package installer (Android 7.0+ safe).
 */
public class ApkFileProvider extends ContentProvider {
    public static final String AUTHORITY = "com.camelcast.client.fileprovider";
    public static final String APK_MIME = "application/vnd.android.package-archive";

    public static File getUpdateDir(Context context) {
        File dir = new File(context.getCacheDir(), "updates");
        if (!dir.exists()) {
            //noinspection ResultOfMethodCallIgnored
            dir.mkdirs();
        }
        return dir;
    }

    public static File getApkFile(Context context, String fileName) {
        String safeName = new File(fileName).getName();
        if (safeName.isEmpty() || !safeName.endsWith(".apk")) {
            safeName = "CamelCast.apk";
        }
        return new File(getUpdateDir(context), safeName);
    }

    public static Uri getUriForApk(String fileName) {
        String safeName = new File(fileName).getName();
        return Uri.parse("content://" + AUTHORITY + "/" + safeName);
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    @Override
    public String getType(Uri uri) {
        return APK_MIME;
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        Context ctx = getContext();
        if (ctx == null) return null;
        String name = uri.getLastPathSegment();
        if (name == null) name = "CamelCast.apk";
        File file = getApkFile(ctx, name);

        String[] cols = (projection != null && projection.length > 0)
                ? projection
                : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor cursor = new MatrixCursor(cols, 1);
        Object[] row = new Object[cols.length];
        for (int i = 0; i < cols.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(cols[i])) {
                row[i] = file.getName();
            } else if (OpenableColumns.SIZE.equals(cols[i])) {
                row[i] = file.exists() ? file.length() : 0L;
            }
        }
        cursor.addRow(row);
        return cursor;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        Context ctx = getContext();
        if (ctx == null) throw new FileNotFoundException("No context");
        String name = uri.getLastPathSegment();
        if (name == null) name = "CamelCast.apk";
        File file = getApkFile(ctx, name);
        if (!file.exists()) {
            throw new FileNotFoundException("APK not found: " + file.getAbsolutePath());
        }
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        return 0;
    }
}
