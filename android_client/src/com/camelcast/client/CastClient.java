package com.camelcast.client;

import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.os.Build;
import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Connects to the PC server TCP video/control and audio streams.
 */
public class CastClient {
    public interface Listener {
        void onConnected(Protocol.ServerInfo server);
        void onVideoFrame(Bitmap bitmap, int width, int height);
        void onStatusUpdate(String mode, int monitorCount, boolean audioEnabled, float serverFps);
        void onApkUpdateInfo(int updatePort, int versionCode, String versionName,
                             String apkFile, boolean apkExists, String changelog);
        void onDisconnected(String reason);
    }

    private final Protocol.ServerInfo server;
    private final Listener listener;
    private volatile boolean running = false;
    private volatile boolean audioMuted = false;

    private Socket videoSocket;
    private OutputStream videoOut;
    private Socket audioSocket;
    private Thread videoThread;
    private Thread audioThread;

    public CastClient(Protocol.ServerInfo server, Listener listener) {
        this.server = server;
        this.listener = listener;
    }

    public Protocol.ServerInfo getServer() {
        return server;
    }

    public boolean isAudioMuted() {
        return audioMuted;
    }

    public void setAudioMuted(boolean muted) {
        this.audioMuted = muted;
    }

    public synchronized void start() {
        if (running) return;
        running = true;
        videoThread = new Thread(this::videoLoop, "CamelVideoClient");
        audioThread = new Thread(this::audioLoop, "CamelAudioClient");
        videoThread.start();
        audioThread.start();
    }

    public synchronized void stop() {
        running = false;
        closeQuietly(videoSocket);
        closeQuietly(audioSocket);
        videoSocket = null;
        audioSocket = null;
        videoOut = null;
    }

    public void sendCommand(final JSONObject cmd) {
        new Thread(() -> {
            try {
                OutputStream out = videoOut;
                if (out != null && running) {
                    byte[] data = (cmd.toString() + "\n").getBytes(StandardCharsets.UTF_8);
                    synchronized (this) {
                        out.write(data);
                        out.flush();
                    }
                }
            } catch (Exception ignored) {}
        }, "CamelCmdSend").start();
    }

    private void videoLoop() {
        String reason = "连接已断开";
        try {
            Socket sock = new Socket();
            sock.setTcpNoDelay(true);
            sock.setReceiveBufferSize(512 * 1024);
            sock.connect(new InetSocketAddress(server.ip, server.tcpPort), 4000);
            sock.setSoTimeout(8000);

            videoSocket = sock;
            videoOut = new BufferedOutputStream(sock.getOutputStream());
            DataInputStream in = new DataInputStream(sock.getInputStream());

            // Identify this Android client to the PC server.
            JSONObject hello = new JSONObject();
            hello.put("cmd", "hello");
            String model = Build.MODEL != null ? Build.MODEL : "Android";
            hello.put("device_name", model);
            sendCommand(hello);

            listener.onConnected(server);

            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inPreferredConfig = Bitmap.Config.RGB_565;

            while (running) {
                int payloadLen = in.readInt();
                int frameType = in.readUnsignedByte();
                int width = in.readInt();
                int height = in.readInt();

                if (payloadLen < 0 || payloadLen > 16 * 1024 * 1024) {
                    reason = "数据包异常";
                    break;
                }

                byte[] payload = payloadLen > 0 ? Protocol.readExact(in, payloadLen) : new byte[0];

                if (frameType == Protocol.FRAME_JPEG && payload.length > 0) {
                    Bitmap bmp = BitmapFactory.decodeByteArray(payload, 0, payload.length, opts);
                    if (bmp != null) {
                        listener.onVideoFrame(bmp, width, height);
                    }
                } else if (frameType == Protocol.FRAME_STATUS && payload.length > 0) {
                    try {
                        String json = new String(payload, StandardCharsets.UTF_8);
                        JSONObject status = new JSONObject(json);
                        listener.onStatusUpdate(
                                status.optString("mode", "mirror"),
                                status.optInt("monitor_count", 1),
                                status.optBoolean("audio_enabled", true),
                                (float) status.optDouble("actual_fps", 0.0)
                        );
                        JSONObject apk = status.optJSONObject("apk_update");
                        if (apk != null) {
                            listener.onApkUpdateInfo(
                                    apk.optInt("update_port", server.updatePort),
                                    apk.optInt("version_code", 1),
                                    apk.optString("version_name", "1.0"),
                                    apk.optString("apk_file", "CamelCast.apk"),
                                    apk.optBoolean("apk_exists", false),
                                    apk.optString("changelog", "")
                            );
                        }
                    } catch (Exception ignored) {}
                }
            }
        } catch (Exception e) {
            if (running) {
                reason = e.getMessage() != null ? e.getMessage() : "无法连接电脑服务器";
            }
        } finally {
            boolean wasRunning = running;
            stop();
            if (wasRunning) {
                listener.onDisconnected(reason);
            }
        }
    }

    private void audioLoop() {
        AudioTrack track = null;
        int currentRate = 0;
        int currentChannels = 0;

        while (running) {
            Socket sock = null;
            try {
                sock = new Socket();
                sock.setTcpNoDelay(true);
                sock.connect(new InetSocketAddress(server.ip, server.audioPort), 4000);
                sock.setSoTimeout(6000);
                audioSocket = sock;

                DataInputStream in = new DataInputStream(sock.getInputStream());

                while (running) {
                    int sampleRate = in.readInt();
                    int channels = in.readUnsignedByte();
                    int pcmLen = in.readInt();

                    if (pcmLen <= 0 || pcmLen > 1024 * 1024 || sampleRate < 8000 || sampleRate > 192000) {
                        break;
                    }

                    byte[] pcm = Protocol.readExact(in, pcmLen);

                    if (track == null || currentRate != sampleRate || currentChannels != channels) {
                        if (track != null) {
                            try {
                                track.stop();
                                track.release();
                            } catch (Exception ignored) {}
                        }
                        int channelConfig = (channels == 1)
                                ? AudioFormat.CHANNEL_OUT_MONO
                                : AudioFormat.CHANNEL_OUT_STEREO;
                        int minBuf = AudioTrack.getMinBufferSize(
                                sampleRate, channelConfig, AudioFormat.ENCODING_PCM_16BIT);
                        int bufSize = Math.max(minBuf * 2, sampleRate * channels * 2 / 10); // ~100ms buffer

                        track = new AudioTrack.Builder()
                                .setAudioAttributes(new AudioAttributes.Builder()
                                        .setUsage(AudioAttributes.USAGE_MEDIA)
                                        .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE)
                                        .build())
                                .setAudioFormat(new AudioFormat.Builder()
                                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                                        .setSampleRate(sampleRate)
                                        .setChannelMask(channelConfig)
                                        .build())
                                .setBufferSizeInBytes(bufSize)
                                .setTransferMode(AudioTrack.MODE_STREAM)
                                .build();
                        track.play();
                        currentRate = sampleRate;
                        currentChannels = channels;
                    }

                    if (!audioMuted && track.getPlayState() == AudioTrack.PLAYSTATE_PLAYING) {
                        track.write(pcm, 0, pcm.length);
                    }
                }
            } catch (Exception ignored) {
                if (!running) break;
                try {
                    Thread.sleep(1000);
                } catch (InterruptedException e) {
                    break;
                }
            } finally {
                closeQuietly(sock);
            }
        }

        if (track != null) {
            try {
                track.stop();
                track.release();
            } catch (Exception ignored) {}
        }
    }

    private static void closeQuietly(Socket s) {
        if (s != null) {
            try {
                s.close();
            } catch (Exception ignored) {}
        }
    }
}
