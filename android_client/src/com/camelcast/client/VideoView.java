package com.camelcast.client;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.SurfaceHolder;
import android.view.SurfaceView;

/**
 * Low-latency SurfaceView that renders incoming JPEG bitmaps from the PC server.
 */
public class VideoView extends SurfaceView implements SurfaceHolder.Callback {
    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Rect srcRect = new Rect();
    private final RectF dstRect = new RectF();
    private volatile boolean surfaceReady = false;
    private volatile boolean stretchFill = false;
    private Bitmap lastBitmap = null;

    public VideoView(Context context) {
        super(context);
        getHolder().addCallback(this);
        setKeepScreenOn(true);
    }

    public void setStretchFill(boolean fill) {
        this.stretchFill = fill;
        if (lastBitmap != null) {
            drawBitmap(lastBitmap);
        }
    }

    public boolean isStretchFill() {
        return stretchFill;
    }

    public void drawBitmap(Bitmap bmp) {
        if (bmp == null || !surfaceReady) return;
        lastBitmap = bmp;

        SurfaceHolder holder = getHolder();
        Canvas canvas = null;
        try {
            canvas = holder.lockCanvas();
            if (canvas == null) return;

            int vw = canvas.getWidth();
            int vh = canvas.getHeight();
            int bw = bmp.getWidth();
            int bh = bmp.getHeight();

            canvas.drawColor(Color.BLACK);
            srcRect.set(0, 0, bw, bh);

            if (stretchFill) {
                dstRect.set(0, 0, vw, vh);
            } else {
                float scale = Math.min((float) vw / bw, (float) vh / bh);
                float dw = bw * scale;
                float dh = bh * scale;
                float left = (vw - dw) * 0.5f;
                float top = (vh - dh) * 0.5f;
                dstRect.set(left, top, left + dw, top + dh);
            }

            canvas.drawBitmap(bmp, srcRect, dstRect, paint);
        } catch (Exception ignored) {
        } finally {
            if (canvas != null) {
                try {
                    holder.unlockCanvasAndPost(canvas);
                } catch (Exception ignored) {}
            }
        }
    }

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        surfaceReady = true;
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        surfaceReady = true;
        if (lastBitmap != null) {
            drawBitmap(lastBitmap);
        }
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        surfaceReady = false;
    }
}
