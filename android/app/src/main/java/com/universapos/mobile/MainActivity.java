package com.universapos.mobile;

import android.os.Bundle;
import android.webkit.WebView;

import androidx.activity.OnBackPressedCallback;

import com.getcapacitor.BridgeActivity;

public class MainActivity extends BridgeActivity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        registerPlugin(ShopLinkPlugin.class);
        super.onCreate(savedInstanceState);
        // Pinned certificate, client certificate and navigation rules for the shop computer's pages (see ShopWebViewClient).
        bridge.setWebViewClient(new ShopWebViewClient(bridge));
        // Back goes back inside the app (from the shop app to the first screen) before it leaves the app.
        getOnBackPressedDispatcher().addCallback(this, new OnBackPressedCallback(true) {
            @Override
            public void handleOnBackPressed() {
                WebView view = bridge.getWebView();
                if (view.canGoBack()) {
                    view.goBack();
                } else {
                    setEnabled(false);
                    getOnBackPressedDispatcher().onBackPressed();
                    setEnabled(true);
                }
            }
        });
    }
}
