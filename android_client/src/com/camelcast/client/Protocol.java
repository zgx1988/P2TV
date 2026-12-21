package com.camelcast.client;

import java.io.DataInputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;

public final class Protocol {
    public static final String APP_ID = "camel_cast";
    public static final int UDP_DISCOVERY_PORT = 19820;
    public static final int TCP_VIDEO_PORT = 19821;
    public static final int TCP_AUDIO_PORT = 19822;
    public static final int HTTP_UPDATE_PORT = 19823;

    public static final byte[] DISCOVER_REQUEST = "CAMEL_DISCOVER_V1".getBytes(StandardCharsets.UTF_8);

    public static final int FRAME_JPEG = 0x01;
    public static final int FRAME_HEARTBEAT = 0x02;
    public static final int FRAME_STATUS = 0x10;

    private Protocol() {}

    public static byte[] readExact(DataInputStream in, int length) throws IOException {
        byte[] buf = new byte[length];
        in.readFully(buf);
        return buf;
    }

    public static final class ServerInfo {
        public final String name;
        public final String ip;
        public final int tcpPort;
        public final int audioPort;
        public final int updatePort;
        public final String mode;
        public final int width;
        public final int height;
        public final boolean audioEnabled;

        public ServerInfo(String name, String ip, int tcpPort, int audioPort,
                          int updatePort, String mode, int width, int height, boolean audioEnabled) {
            this.name = name;
            this.ip = ip;
            this.tcpPort = tcpPort;
            this.audioPort = audioPort;
            this.updatePort = updatePort;
            this.mode = mode;
            this.width = width;
            this.height = height;
            this.audioEnabled = audioEnabled;
        }
    }
}
