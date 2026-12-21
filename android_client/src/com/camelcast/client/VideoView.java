package com.camelcast.client;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.view.GestureDetector;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.SurfaceHolder;
import android.view.SurfaceView;

/**
 * Low-latency SurfaceView supporting aspect-fit/fill, pinch-to-zoom,
 * single-finger pan when zoomed in, double-tap zoom toggle, and single-tap callback.
 */
public class VideoView extends SurfaceView implements SurfaceHolder.Callback {
    public interface OnSingleTapListener {
        void onSingleTap();
    }

    public interface OnZoomChangeListener {
        void onZoomChanged(float zoom);
    }

    private static final float MIN_ZOOM = 1.0f;
    private static final float MAX_ZOOM = 5.0f;

    private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private final Rect srcRect = new Rect();
    private final RectF dstRect = new RectF();
    private final Object renderLock = new Object();

    private volatile boolean surfaceReady = false;
    private volatile boolean stretchFill = false;
    private Bitmap lastBitmap = null;

    private float zoom = 1.0f;
    private float panX = 0f;
    private float panY = 0f;
    private float lastTouchX = 0f;
    private float lastTouchY = 0f;
    private boolean isDragging = false;
    private boolean isScaling = false;

    private final ScaleGestureDetector scaleDetector;
    private final GestureDetector gestureDetector;
    private OnSingleTapListener singleTapListener;
    private OnZoomChangeListener zoomChangeListener;

    public VideoView(Context context) {
        super(context);
        getHolder().addCallback(this);
        setKeepScreenOn(true);

        scaleDetector = new ScaleGestureDetector(context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
            @Override
            public boolean onScaleBegin(ScaleGestureDetector detector) {
                isScaling = true;
                return true;
            }

            @Override
            public boolean onScale(ScaleGestureDetector detector) {
                float factor = detector.getScaleFactor();
                if (Float.isNaN(factor) || Float.isInfinite(factor)) return false;

                float oldZoom = zoom;
                float newZoom = Math.max(MIN_ZOOM, Math.min(MAX_ZOOM, oldZoom * factor));
                if (Math.abs(newZoom - oldZoom) < 0.001f) return true;

                // Keep focus point stable while pinching
                float cx = getWidth() * 0.5f;
                float cy = getHeight() * 0.5f;
                float fx = detector.getFocusX() - cx;
                float fy = detector.getFocusY() - cy;
                float ratio = newZoom / oldZoom;
                panX = (panX - fx) * ratio + fx;
                panY = (panY - fy) * ratio + fy;
                zoom = newZoom;

                if (zoom <= 1.01f) {
                    zoom = 1.0f;
                    panX = 0f;
                    panY = 0f;
                } else {
                    clampPan();
                }
                notifyZoomChanged();
                redrawLast();
                return true;
            }

            @Override
            public void onScaleEnd(ScaleGestureDetector detector) {
                isScaling = false;
            }
        });

        gestureDetector = new GestureDetector(context, new GestureDetector.SimpleOnGestureListener() {
            @Override
            public boolean onSingleTapConfirmed(MotionEvent e) {
                if (singleTapListener != null) {
                    singleTapListener.onSingleTap();
                }
                return true;
            }

            @Override
            public boolean onDoubleTap(MotionEvent e) {
                if (zoom > 1.2f) {
                    resetZoom();
                } else {
                    float cx = getWidth() * 0.5f;
                    float cy = getHeight() * 0.5f;
                    zoom = 2.5f;
                    panX = (cx - e.getX()) * (zoom - 1f);
                    panY = (cy - e.getY()) * (zoom - 1f);
                    clampPan();
                    notifyZoomChanged();
                    redrawLast();
                }
                return true;
            }
        });
    }

    public void setOnSingleTapListener(OnSingleTapListener listener) {
        this.singleTapListener = listener;
    }

    public void setOnZoomChangeListener(OnZoomChangeListener listener) {
        this.zoomChangeListener = listener;
    }

    public float getZoom() {
        return zoom;
    }

    public void resetZoom() {
        zoom = 1.0f;
        panX = 0f;
        panY = 0f;
        notifyZoomChanged();
        redrawLast();
    }

    public void setStretchFill(boolean fill) {
        this.stretchFill = fill;
        clampPan();
        redrawLast();
    }

    public boolean isStretchFill() {
        return stretchFill;
    }

    private void notifyZoomChanged() {
        if (zoomChangeListener != null) {
            zoomChangeListener.onZoomChanged(zoom);
        }
    }

    private void clampPan() {
        int vw = getWidth();
        int vh = getHeight();
        if (vw <= 0 || vh <= 0) return;

        float maxPanX = Math.max(0f, (vw * zoom - vw) * 0.5f);
        float maxPanY = Math.max(0f, (vh * zoom - vh) * 0.5f);
        if (panX > maxPanX) panX = maxPanX;
        if (panX < -maxPanX) panX = -maxPanX;
        if (panY > maxPanY) panY = maxPanY;
        if (panY < -maxPanY) panY = -maxPanY;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        scaleDetector.onTouchEvent(event);
        gestureDetector.onTouchEvent(event);

        int action = event.getActionMasked();
        switch (action) {
            case MotionEvent.ACTION_DOWN:
                lastTouchX = event.getX();
                lastTouchY = event.getY();
                isDragging = false;
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
                isDragging = false;
                break;
            case MotionEvent.ACTION_MOVE:
                if (!isScaling && event.getPointerCount() == 1 && zoom > 1.01f) {
                    float dx = event.getX() - lastTouchX;
                    float dy = event.getY() - lastTouchY;
                    if (Math.abs(dx) > 1f || Math.abs(dy) > 1f) {
                        isDragging = true;
                        panX += dx;
                        panY += dy;
                        clampPan();
                        redrawLast();
                    }
                    lastTouchX = event.getX();
                    lastTouchY = event.getY();
                } else {
                    lastTouchX = event.getX();
                    lastTouchY = event.getY();
                }
                break;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                isDragging = false;
                break;
        }
        return true;
    }

    private void redrawLast() {
        Bitmap bmp = lastBitmap;
        if (bmp != null) {
            drawBitmap(bmp);
        }
    }

    public void drawBitmap(Bitmap bmp) {
        if (bmp == null || !surfaceReady) return;
        lastBitmap = bmp;

        synchronized (renderLock) {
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

                float baseLeft, baseTop, baseW, baseH;
                if (stretchFill) {
                    baseW = vw;
                    baseH = vh;
                    baseLeft = 0f;
                    baseTop = 0f;
                } else {
                    float scale = Math.min((float) vw / bw, (float) vh / bh);
                    baseW = bw * scale;
                    baseH = bh * scale;
                    baseLeft = (vw - baseW) * 0.5f;
                    baseTop = (vh - baseH) * 0.5f;
                }

                float cx = vw * 0.5f;
                float cy = vh * 0.5f;
                float dw = baseW * zoom;
                float dh = baseH * zoom;
                float offsetX = (baseLeft + baseW * 0.5f - cx) * zoom + panX;
                float offsetY = (baseTop + baseH * 0.5f - cy) * zoom + panY;

                float left = cx + offsetX - dw * 0.5f;
                float top = cy + offsetY - dh * 0.5f;
                dstRect.set(left, top, left + dw, top + dh);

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
    }

    @Override
    public void surfaceCreated(SurfaceHolder holder) {
        surfaceReady = true;
    }

    @Override
    public void surfaceChanged(SurfaceHolder holder, int format, int width, int height) {
        surfaceReady = true;
        clampPan();
        redrawLast();
    }

    @Override
    public void surfaceDestroyed(SurfaceHolder holder) {
        surfaceReady = false;
    }
}
