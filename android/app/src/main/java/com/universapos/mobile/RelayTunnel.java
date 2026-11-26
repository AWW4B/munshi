package com.universapos.mobile;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import okio.ByteString;

/**
 * Away from the shop's Wi-Fi: a loopback port whose every connection becomes one WebSocket to the relay, which hands the bytes to
 * the shop computer. The TLS to the shop computer runs inside these bytes (pinned certificate, this phone's client certificate), so the
 * cloud sees only ciphertext. shortcut: no back-pressure on uploads (OkHttp queues up to 16 MB), fine for shop-sized requests.
 */
final class RelayTunnel {
    static final int UNREACHABLE = -1;
    static final int HUB_OFFLINE = 4404;
    private static final OkHttpClient HTTP = new OkHttpClient.Builder().pingInterval(30, TimeUnit.SECONDS).readTimeout(0, TimeUnit.SECONDS).build();

    private final String url;
    private ServerSocket server;
    volatile int lastClose;     // latest relay close code: 4404 means the shop computer is not connected; -1 the relay did not answer

    RelayTunnel(String shopId) {
        url = BuildConfig.RELAY + "/phone/" + shopId;
    }

    synchronized int port() throws IOException {
        if (server == null) {
            server = new ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"));
            Thread accept = new Thread(() -> {
                try {
                    while (true) bridge(server.accept());
                } catch (IOException ignored) { }
            }, "shop-relay-accept");
            accept.setDaemon(true);
            accept.start();
        }
        return server.getLocalPort();
    }

    private void bridge(Socket socket) throws IOException {
        OutputStream toApp = socket.getOutputStream();
        WebSocket ws = HTTP.newWebSocket(new Request.Builder().url(url).build(), new WebSocketListener() {
            @Override public void onMessage(WebSocket w, ByteString bytes) {
                try { toApp.write(bytes.toByteArray()); toApp.flush(); } catch (IOException e) { w.cancel(); }
            }
            @Override public void onClosing(WebSocket w, int code, String reason) { lastClose = code; w.close(1000, null); closeQuietly(socket); }
            @Override public void onFailure(WebSocket w, Throwable t, Response r) { lastClose = UNREACHABLE; closeQuietly(socket); }
        });
        Thread up = new Thread(() -> {
            byte[] buf = new byte[16384];
            try {
                InputStream in = socket.getInputStream();
                int n;
                while ((n = in.read(buf)) > 0) ws.send(ByteString.of(buf, 0, n));
            } catch (IOException ignored) { }
            ws.close(1000, null);
        }, "shop-relay-up");
        up.setDaemon(true);
        up.start();
    }

    private static void closeQuietly(Socket s) { try { s.close(); } catch (IOException ignored) { } }
}
