package pk.munshi.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.Socket;
import java.net.SocketTimeoutException;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.Principal;
import java.security.PrivateKey;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.KeyManager;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLEngine;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509ExtendedKeyManager;
import javax.net.ssl.X509TrustManager;

/**
 * The link between this phone and ONE shop computer (docs/DESKTOP_HUB.md).
 *
 * What is kept on the phone (app-private storage; the private key itself is in the Android Keystore and never leaves it):
 *   hub_id, business name, the shop server's certificate fingerprint (the pin), the addresses it was last reached at, the pairing
 *   id while waiting for approval, and the client certificate the shop server issued for this phone's key.
 *
 * Every connection to the shop server is TLS and is accepted ONLY if the server's certificate has the pinned fingerprint; no
 * certificate authority, host name or user tap can override that. After approval the phone also presents its client certificate.
 */
final class ShopLink {
    static final int DISCOVERY_PORT = 47844;
    private static final String PREFS = "munshi.shoplink";
    private final SharedPreferences prefs;

    ShopLink(Context context) {
        prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // ------------------------------------------------------------------ stored state
    String state() { return prefs.getString("state", "none"); }          // none | pending | paired
    String hubId() { return prefs.getString("hub_id", ""); }
    String fingerprint() { return prefs.getString("fingerprint", ""); }
    String business() { return prefs.getString("business", ""); }
    String current() { return prefs.getString("current", ""); }          // host:port that answered last
    String clientCertPem() { return prefs.getString("cert", ""); }

    List<String> addresses() {
        List<String> out = new ArrayList<>();
        try {
            JSONArray array = new JSONArray(prefs.getString("addresses", "[]"));
            for (int i = 0; i < array.length(); i++) out.add(array.getString(i));
        } catch (Exception ignored) { }
        return out;
    }

    JSONObject describe() throws Exception {
        JSONObject out = new JSONObject();
        out.put("state", state());
        out.put("hubId", hubId());
        out.put("business", business());
        out.put("addresses", new JSONArray(addresses()));
        out.put("current", current());
        out.put("deviceId", prefs.getString("device_id", ""));
        out.put("words", prefs.getString("words", ""));
        out.put("checkCode", fingerprint().isEmpty() ? "" : checkCode(fingerprint()));
        out.put("keyProtection", DeviceKey.exists() ? DeviceKey.protection() : "");
        return out;
    }

    void forget() {
        prefs.edit().clear().apply();
        DeviceKey.delete();
    }

    private void remember(String address) {
        List<String> list = addresses();
        list.remove(address);
        list.add(0, address);
        while (list.size() > 6) list.remove(list.size() - 1);
        prefs.edit().putString("addresses", new JSONArray(list).toString()).putString("current", address).apply();
    }

    // ------------------------------------------------------------------ pinning
    static String sha256Hex(byte[] data) throws Exception {
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(data);
        StringBuilder sb = new StringBuilder();
        for (byte b : digest) sb.append(String.format(Locale.ROOT, "%02x", b));
        return sb.toString();
    }

    /** Same as the shop server's check_code(): 10 base32 characters of the fingerprint, shown as XXXXX-XXXXX. */
    static String checkCode(String fpHex) {
        byte[] bytes = new byte[7];
        for (int i = 0; i < 7; i++) bytes[i] = (byte) Integer.parseInt(fpHex.substring(i * 2, i * 2 + 2), 16);
        String alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
        StringBuilder out = new StringBuilder();
        int buffer = 0, bits = 0;
        for (byte b : bytes) {
            buffer = (buffer << 8) | (b & 0xff);
            bits += 8;
            while (bits >= 5 && out.length() < 10) {
                out.append(alphabet.charAt((buffer >> (bits - 5)) & 31));
                bits -= 5;
            }
        }
        return out.substring(0, 5) + "-" + out.substring(5, 10);
    }

    /** Accepts exactly one server certificate: the pinned one. With an empty pin it records what it saw (manual pairing, checked by code). */
    static final class PinningTrust implements X509TrustManager {
        final String pin;
        String seen = "";

        PinningTrust(String pin) { this.pin = pin; }

        @Override public void checkClientTrusted(X509Certificate[] chain, String authType) throws java.security.cert.CertificateException {
            throw new java.security.cert.CertificateException("not a server");
        }

        @Override public void checkServerTrusted(X509Certificate[] chain, String authType) throws java.security.cert.CertificateException {
            try {
                seen = sha256Hex(chain[0].getEncoded());
            } catch (Exception e) {
                throw new java.security.cert.CertificateException("unreadable certificate");
            }
            if (!pin.isEmpty() && !pin.equalsIgnoreCase(seen)) throw new java.security.cert.CertificateException("This is not your shop computer.");
        }

        @Override public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
    }

    X509Certificate[] clientChain() {
        String pem = clientCertPem();
        if (pem.isEmpty()) return null;
        try {
            String body = pem.replace("-----BEGIN CERTIFICATE-----", "").replace("-----END CERTIFICATE-----", "").replaceAll("\\s", "");
            byte[] der = Base64.decode(body, Base64.DEFAULT);
            X509Certificate cert = (X509Certificate) CertificateFactory.getInstance("X.509").generateCertificate(new ByteArrayInputStream(der));
            return new X509Certificate[]{cert};
        } catch (Exception e) {
            return null;
        }
    }

    /** Presents this phone's client certificate (key in the Keystore) when the shop server asks for one. */
    private final class ClientKeys extends X509ExtendedKeyManager {
        @Override public String chooseClientAlias(String[] keyType, Principal[] issuers, Socket socket) { return clientChain() != null ? "munshi" : null; }
        @Override public String chooseEngineClientAlias(String[] keyType, Principal[] issuers, SSLEngine engine) { return chooseClientAlias(keyType, issuers, null); }
        @Override public String chooseServerAlias(String keyType, Principal[] issuers, Socket socket) { return null; }
        @Override public String[] getClientAliases(String keyType, Principal[] issuers) { return clientChain() != null ? new String[]{"munshi"} : null; }
        @Override public String[] getServerAliases(String keyType, Principal[] issuers) { return null; }
        @Override public X509Certificate[] getCertificateChain(String alias) { return clientChain(); }
        @Override public PrivateKey getPrivateKey(String alias) {
            try { return DeviceKey.privateKey(); } catch (Exception e) { return null; }
        }
    }

    static final class Reply {
        int status;
        JSONObject body;
        String seenFingerprint;
    }

    /** One HTTPS request to the shop server at host:port, pinned, with the client certificate when the phone has one. */
    Reply request(String address, String pin, String method, String path, JSONObject json, boolean signed, boolean embedKey, int timeoutMs) throws Exception {
        PinningTrust trust = new PinningTrust(pin);
        SSLContext ctx = SSLContext.getInstance("TLS");
        ctx.init(new KeyManager[]{new ClientKeys()}, new TrustManager[]{trust}, null);
        HttpsURLConnection conn = (HttpsURLConnection) new URL("https://" + address + path).openConnection();
        conn.setSSLSocketFactory(ctx.getSocketFactory());
        conn.setHostnameVerifier((host, session) -> true);       // the certificate pin above is the check, not the name
        conn.setConnectTimeout(timeoutMs);
        conn.setReadTimeout(Math.max(timeoutMs, 8000));
        conn.setRequestMethod(method);
        conn.setRequestProperty("Accept", "application/json");
        byte[] body = json == null ? new byte[0] : json.toString().getBytes(StandardCharsets.UTF_8);
        if (signed) conn.setRequestProperty("Munshi-Proof", DeviceKey.proof(method, path, body, embedKey));
        if (json != null) {
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            try (OutputStream out = conn.getOutputStream()) { out.write(body); }
        }
        Reply reply = new Reply();
        try {
            reply.status = conn.getResponseCode();
            InputStream in = reply.status < 400 ? conn.getInputStream() : conn.getErrorStream();
            ByteArrayOutputStream buffer = new ByteArrayOutputStream();
            if (in != null) {
                byte[] chunk = new byte[4096];
                int n;
                while ((n = in.read(chunk)) > 0) buffer.write(chunk, 0, n);
                in.close();
            }
            String text = buffer.toString("UTF-8");
            JSONObject parsed;
            try { parsed = text.isEmpty() ? new JSONObject() : new JSONObject(text); } catch (org.json.JSONException notJson) { parsed = new JSONObject(); }
            reply.body = parsed;
        } finally {
            reply.seenFingerprint = trust.seen;
            conn.disconnect();
        }
        return reply;
    }

    // ------------------------------------------------------------------ pairing
    /**
     * Claim a pairing. From a QR code: {h, a[], f, p, c}. Typed by hand: {a[], c, check} (no fingerprint: the server's certificate
     * is checked against the 10-character check code instead, then pinned).
     */
    JSONObject pair(JSONObject payload, String platform, String appVersion) throws Exception {
        JSONArray given = payload.optJSONArray("a");
        String pin = payload.optString("f", "").toLowerCase(Locale.ROOT);
        String check = payload.optString("check", "").toUpperCase(Locale.ROOT).replace(" ", "");
        String code = payload.optString("c", "").toUpperCase(Locale.ROOT).replace("-", "").replace(" ", "");
        String pairingId = payload.optString("p", "");
        if (given == null || given.length() == 0 || code.isEmpty()) throw new ShopLinkError("That code is not a Munshi pairing code.");
        if (pin.isEmpty() && check.isEmpty()) throw new ShopLinkError("Enter the check code shown on the computer.");
        Exception last = null;
        for (int i = 0; i < given.length(); i++) {
            String address = given.getString(i).trim();
            try {
                // 1. Who answers at this address? Its certificate must match the pin (or the typed check code).
                Reply hello = request(address, pin, "GET", "/v1/hub/hello", null, false, false, 4000);
                String fp = pin.isEmpty() ? hello.seenFingerprint : pin;
                if (pin.isEmpty() && !checkCode(fp).replace("-", "").equals(check.replace("-", ""))) {
                    throw new ShopLinkError("The check code does not match this computer. Make sure you typed the address and code from YOUR shop computer.");
                }
                String hubId = hello.body.optString("hub_id", "");
                if (!payload.optString("h", hubId).equals(hubId)) throw new ShopLinkError("This code belongs to a different shop computer.");
                // 2. A new key for this pairing, made inside the Keystore; then claim with a proof signed by it.
                DeviceKey.create();
                JSONObject claim = new JSONObject();
                claim.put("pairing_id", pairingId);
                claim.put("code", code);
                claim.put("jwk", DeviceKey.jwk());
                claim.put("platform", platform);
                claim.put("app_version", appVersion);
                claim.put("key_protection", DeviceKey.protection());
                Reply reply = request(address, fp, "POST", "/v1/pairing/claim", claim, true, true, 6000);
                if (reply.status != 201) {
                    DeviceKey.delete();
                    throw new ShopLinkError(reply.body.optString("error", "The computer did not accept the code."));
                }
                prefs.edit().clear()
                        .putString("state", "pending").putString("hub_id", hubId).putString("fingerprint", fp)
                        .putString("pairing_id", reply.body.optString("pairing_id", pairingId)).putString("device_id", reply.body.optString("device_id"))
                        .putString("words", reply.body.optString("verification_words")).putString("business", payload.optString("n", ""))
                        .apply();
                List<String> all = new ArrayList<>();
                for (int j = 0; j < given.length(); j++) all.add(given.getString(j).trim());
                prefs.edit().putString("addresses", new JSONArray(all).toString()).apply();
                remember(address);
                return describe();
            } catch (ShopLinkError e) {
                throw e;
            } catch (Exception e) {
                last = e;      // not reachable at this address: try the next one the computer listed
            }
        }
        throw new ShopLinkError(friendly(last));
    }

    /** While waiting for the owner: ask whether the computer allowed this phone; if so, collect the certificate. */
    JSONObject poll() throws Exception {
        if (!"pending".equals(state())) return describe();
        String address = current();
        Reply status = request(address, fingerprint(), "GET", "/v1/pairing/" + prefs.getString("pairing_id", ""), null, true, false, 5000);
        String deviceStatus = status.body.optString("device_status", "");
        String code = status.body.optString("code", "");
        if ("device_revoked".equals(code) || "revoked".equals(deviceStatus) || "rejected".equals(status.body.optString("status"))) {
            forget();
            throw new ShopLinkError("The shop computer did not allow this phone.");
        }
        if ("device_pending".equals(code) || "pending".equals(deviceStatus)) return describe();
        Reply cert = request(address, fingerprint(), "POST", "/v1/hub/certificate", new JSONObject(), true, false, 6000);
        if (cert.status == 200) {
            prefs.edit().putString("state", "paired").putString("cert", cert.body.optString("certificate"))
                    .putString("business", cert.body.optString("business", business())).remove("pairing_id").apply();
        } else if (cert.status == 401 && !"device_pending".equals(cert.body.optString("code"))) {
            forget();
            throw new ShopLinkError(cert.body.optString("error", "The shop computer did not allow this phone."));
        }
        return describe();
    }

    // ------------------------------------------------------------------ finding the computer
    /** The address that answers now: the last good one, the others it had, then a broadcast on the Wi-Fi in case its address changed. */
    JSONObject connect() throws Exception {
        if (!"paired".equals(state())) throw new ShopLinkError("This phone is not connected to a shop computer.");
        List<String> tried = new ArrayList<>();
        for (String address : addresses()) {
            tried.add(address);
            JSONObject ok = tryAddress(address, false);
            if (ok != null) return ok;
        }
        for (String address : discover()) {
            if (tried.contains(address)) continue;
            JSONObject ok = tryAddress(address, false);
            if (ok != null) return ok;
        }
        // Not on the shop Wi-Fi: through the Munshi cloud, over a loopback port (RelayTunnel). The pin and client certificate still apply.
        if (tunnel == null) tunnel = new RelayTunnel(hubId());
        tunnel.lastClose = 0;
        JSONObject ok = tryAddress("127.0.0.1:" + tunnel.port(), true);
        if (ok != null) return ok;
        throw new ShopLinkError(tunnel.lastClose == RelayTunnel.HUB_OFFLINE ? "hub_offline" : "offline");
    }

    private RelayTunnel tunnel;

    private JSONObject tryAddress(String address, boolean viaInternet) throws Exception {
        try {
            Reply hello = request(address, fingerprint(), "GET", "/v1/hub/hello", null, false, false, viaInternet ? 10000 : 2500);
            if (!hubId().equals(hello.body.optString("hub_id"))) return null;
            if (!hello.body.optBoolean("paired", false)) {
                String status = hello.body.optString("device_status", "");
                if ("revoked".equals(status) || status.isEmpty()) {
                    forget();
                    throw new ShopLinkError("This phone was removed from the shop. Connect it again.");
                }
                throw new ShopLinkError("This phone is paused. Ask the shop owner.");
            }
            if (!viaInternet) remember(address);        // a loopback port changes every run: never kept
            if (!hello.body.optString("business").isEmpty()) prefs.edit().putString("business", hello.body.optString("business")).apply();
            JSONObject out = describe();
            out.put("url", "https://" + address + "/app/");
            out.put("via", viaInternet ? "internet" : "wifi");
            return out;
        } catch (ShopLinkError e) {
            throw e;
        } catch (Exception e) {
            return null;
        }
    }

    /** "MUNSHI-DISCOVER <hub id>" to the Wi-Fi's broadcast address; only our computer answers, and only to someone who knows its id. */
    List<String> discover() {
        List<String> found = new ArrayList<>();
        try (DatagramSocket socket = new DatagramSocket()) {
            socket.setBroadcast(true);
            socket.setSoTimeout(700);
            byte[] ask = ("MUNSHI-DISCOVER " + hubId()).getBytes(StandardCharsets.US_ASCII);
            socket.send(new DatagramPacket(ask, ask.length, InetAddress.getByName("255.255.255.255"), DISCOVERY_PORT));
            long until = System.currentTimeMillis() + 1500;
            while (System.currentTimeMillis() < until) {
                byte[] buffer = new byte[128];
                DatagramPacket packet = new DatagramPacket(buffer, buffer.length);
                try {
                    socket.receive(packet);
                } catch (SocketTimeoutException timeout) {
                    break;
                }
                String[] parts = new String(packet.getData(), 0, packet.getLength(), StandardCharsets.US_ASCII).trim().split(" ");
                if (parts.length == 3 && "MUNSHI-HUB".equals(parts[0]) && hubId().equals(parts[1])) {
                    String address = packet.getAddress().getHostAddress() + ":" + Integer.parseInt(parts[2]);
                    if (!found.contains(address)) found.add(address);
                }
            }
        } catch (Exception ignored) { }
        return found;
    }

    static String friendly(Exception e) {
        if (e == null) return "Could not reach the shop computer.";
        String text = String.valueOf(e.getMessage());
        if (text.contains("not your shop computer")) return "This is not your shop computer. Scan the code shown on YOUR shop computer.";
        return "Could not reach the shop computer. Make sure this phone is on the same Wi-Fi as the computer, and that Munshi is open there.";
    }

    static final class ShopLinkError extends Exception {
        ShopLinkError(String message) { super(message); }
    }
}
