package com.universapos.mobile;

import android.net.Uri;
import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.webkit.ClientCertRequest;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;

import com.getcapacitor.Bridge;
import com.getcapacitor.BridgeWebViewClient;

import java.security.PrivateKey;
import java.security.cert.X509Certificate;

/**
 * The window's rules for the shop computer's pages:
 *  - its self-made certificate is accepted only if it is exactly the pinned one, and only for the address the app opened
 *    (any other certificate problem anywhere is refused, as Android does by default);
 *  - when the computer asks for a client certificate, this phone's (key in the Keystore) is given, to that address only;
 *  - links inside the shop app stay in the window; if the computer stops answering, the app's own first screen comes back.
 */
public class ShopWebViewClient extends BridgeWebViewClient {
    private static ShopLink link;
    private static String origin;       // https://host:port of the shop computer the app opened

    private final Bridge bridge;

    public ShopWebViewClient(Bridge bridge) {
        super(bridge);
        this.bridge = bridge;
    }

    static synchronized void allow(ShopLink shopLink, String url) {
        link = shopLink;
        if (url == null) { origin = null; return; }
        Uri uri = Uri.parse(url);
        origin = uri.getScheme() + "://" + uri.getHost() + ":" + uri.getPort();
    }

    private static synchronized boolean isShop(String url) {
        if (origin == null || url == null) return false;
        Uri uri = Uri.parse(url);
        return origin.equals(uri.getScheme() + "://" + uri.getHost() + ":" + uri.getPort());
    }

    private static byte[] der(SslCertificate certificate) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                X509Certificate x509 = certificate.getX509Certificate();
                return x509 != null ? x509.getEncoded() : null;
            }
            Bundle state = SslCertificate.saveState(certificate);
            return state.getByteArray("x509-certificate");
        } catch (Exception e) {
            return null;
        }
    }

    @Override
    public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
        try {
            byte[] encoded = der(error.getCertificate());
            if (link != null && isShop(error.getUrl()) && encoded != null && ShopLink.sha256Hex(encoded).equalsIgnoreCase(link.fingerprint())) {
                handler.proceed();
                return;
            }
        } catch (Exception ignored) { }
        handler.cancel();
    }

    @Override
    public void onReceivedClientCertRequest(WebView view, ClientCertRequest request) {
        String url = "https://" + request.getHost() + ":" + request.getPort() + "/";
        X509Certificate[] chain = link != null ? link.clientChain() : null;
        if (chain != null && isShop(url)) {
            try {
                PrivateKey key = DeviceKey.privateKey();
                if (key != null) { request.proceed(key, chain); return; }
            } catch (Exception ignored) { }
        }
        request.ignore();
    }

    @Override
    public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
        if (isShop(request.getUrl().toString())) return false;
        return super.shouldOverrideUrlLoading(view, request);
    }

    @Override
    public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
        super.onReceivedError(view, request, error);
        if (request.isForMainFrame() && isShop(request.getUrl().toString())) {
            view.loadUrl(bridge.getAppUrl() + "#offline");       // back to the first screen, which explains and retries
        }
    }
}
