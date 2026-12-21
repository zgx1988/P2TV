package com.camelcast.client;

import android.content.Context;
import android.net.wifi.WifiManager;
import org.json.JSONObject;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;

/**
 * Listens for PC server UDP beacons and actively broadcasts discovery probes
 * so the Android app connects automatically on the same LAN.
 */
public class DiscoveryClient {
    public interface Listener {
        void onServerFound(Protocol.ServerInfo server);
    }

    private final Context context;
    private final Listener listener;
    private volatile boolean running = false;
    private Thread listenThread;
    private Thread probeThread;
    private DatagramSocket socket;
    private WifiManager.MulticastLock multicastLock;

    public DiscoveryClient(Context context, Listener listener) {
        this.context = context.getApplicationContext();
        this.listener = listener;
    }

    public synchronized void start() {
        if (running) return;
        running = true;

        try {
            WifiManager wm = (WifiManager) context.getSystemService(Context.WIFI_SERVICE);
            if (wm != null) {
                multicastLock = wm.createMulticastLock("camel_cast_discovery");
                multicastLock.setReferenceCounted(false);
                multicastLock.acquire();
            }
        } catch (Exception ignored) {}

        listenThread = new Thread(this::listenLoop, "CamelDiscoveryListen");
        probeThread = new Thread(this::probeLoop, "CamelDiscoveryProbe");
        listenThread.start();
        probeThread.start();
    }

    public synchronized void stop() {
        running = false;
        if (socket != null) {
            try {
                socket.close();
            } catch (Exception ignored) {}
            socket = null;
        }
        if (listenThread != null) {
            listenThread.interrupt();
            listenThread = null;
        }
        if (probeThread != null) {
            probeThread.interrupt();
            probeThread = null;
        }
        if (multicastLock != null && multicastLock.isHeld()) {
            try {
                multicastLock.release();
            } catch (Exception ignored) {}
            multicastLock = null;
        }
    }

    private void listenLoop() {
        try {
            DatagramSocket ds = new DatagramSocket(null);
            ds.setReuseAddress(true);
            ds.setBroadcast(true);
            ds.bind(new InetSocketAddress(Protocol.UDP_DISCOVERY_PORT));
            ds.setSoTimeout(1000);
            socket = ds;

            byte[] buf = new byte[4096];
            while (running) {
                try {
                    DatagramPacket pkt = new DatagramPacket(buf, buf.length);
                    ds.receive(pkt);
                    String text = new String(pkt.getData(), 0, pkt.getLength(), StandardCharsets.UTF_8);
                    if (!text.startsWith("{")) continue;
                    JSONObject obj = new JSONObject(text);
                    if (!Protocol.APP_ID.equals(obj.optString("app"))) continue;

                    String senderIp = pkt.getAddress().getHostAddress();
                    String advertisedIp = obj.optString("ip", senderIp);
                    String ip = (senderIp != null && !senderIp.isEmpty() && !"0.0.0.0".equals(senderIp))
                            ? senderIp : advertisedIp;

                    Protocol.ServerInfo info = new Protocol.ServerInfo(
                            obj.optString("name", "Windows PC"),
                            ip,
                            obj.optInt("tcp_port", Protocol.TCP_VIDEO_PORT),
                            obj.optInt("audio_port", Protocol.TCP_AUDIO_PORT),
                            obj.optInt("update_port", Protocol.HTTP_UPDATE_PORT),
                            obj.optString("mode", "mirror"),
                            obj.optInt("width", 1920),
                            obj.optInt("height", 1080),
                            obj.optBoolean("audio_enabled", true)
                    );
                    listener.onServerFound(info);
                } catch (Exception ignored) {
                    // Timeout or malformed packet — keep listening.
                }
            }
        } catch (Exception ignored) {
        } finally {
            if (socket != null) {
                try {
                    socket.close();
                } catch (Exception ignored) {}
                socket = null;
            }
        }
    }

    private void probeLoop() {
        while (running) {
            try {
                DatagramSocket ds = socket;
                if (ds != null && !ds.isClosed()) {
                    InetAddress bcast = InetAddress.getByName("255.255.255.255");
                    DatagramPacket pkt = new DatagramPacket(
                            Protocol.DISCOVER_REQUEST,
                            Protocol.DISCOVER_REQUEST.length,
                            bcast,
                            Protocol.UDP_DISCOVERY_PORT
                    );
                    ds.send(pkt);
                }
            } catch (Exception ignored) {}

            try {
                Thread.sleep(1500);
            } catch (InterruptedException e) {
                break;
            }
        }
    }
}
