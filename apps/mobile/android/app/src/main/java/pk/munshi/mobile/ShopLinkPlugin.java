package pk.munshi.mobile;

import android.content.Intent;
import android.os.Build;

import androidx.activity.result.ActivityResult;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.ActivityCallback;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.journeyapps.barcodescanner.ScanIntentResult;
import com.journeyapps.barcodescanner.ScanOptions;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * What the app's own first screen (www/launcher.js) may ask the phone to do: scan the computer's QR code, pair, wait for approval,
 * find the computer and open the shop. Only the bundled first screen uses it; the shop pages served by the computer do not need it.
 * Network work runs off the main thread.
 */
@CapacitorPlugin(name = "ShopLink")
public class ShopLinkPlugin extends Plugin {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private ShopLink link;

    @Override
    public void load() {
        link = new ShopLink(getContext());
    }

    private static JSObject js(JSONObject value) throws Exception {
        return JSObject.fromJSONObject(value);
    }

    private void fail(PluginCall call, Exception e) {
        call.reject(e instanceof ShopLink.ShopLinkError ? e.getMessage() : ShopLink.friendly(e), e instanceof ShopLink.ShopLinkError ? "shop_link" : "network");
    }

    @PluginMethod
    public void info(PluginCall call) {
        try { call.resolve(js(link.describe())); } catch (Exception e) { fail(call, e); }
    }

    @PluginMethod
    public void scan(PluginCall call) {
        ScanOptions options = new ScanOptions()
                .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                .setPrompt("Point the camera at the code on the shop computer")
                .setBeepEnabled(false)
                .setOrientationLocked(false);
        Intent intent = options.createScanIntent(getActivity());
        startActivityForResult(call, intent, "scanned");
    }

    @ActivityCallback
    private void scanned(PluginCall call, ActivityResult result) {
        if (call == null) return;
        ScanIntentResult scan = ScanIntentResult.parseActivityResult(result.getResultCode(), result.getData());
        if (scan.getContents() == null) { call.reject("cancelled", "cancelled"); return; }
        JSObject out = new JSObject();
        out.put("text", scan.getContents());
        call.resolve(out);
    }

    /** {payload: {...}} from the QR code, or {payload: {a: ["192.168.1.5:47843"], c: "ABCD2345", check: "ABCDE-FGHIJ"}} typed by hand. */
    @PluginMethod
    public void pair(PluginCall call) {
        JSObject payload = call.getObject("payload");
        if (payload == null) { call.reject("No pairing details."); return; }
        String platform = "Android " + Build.VERSION.RELEASE + " (" + Build.MANUFACTURER + " " + Build.MODEL + ")";
        worker.execute(() -> {
            try { call.resolve(js(link.pair(payload, platform.length() > 40 ? platform.substring(0, 40) : platform, BuildConfig.VERSION_NAME))); }
            catch (Exception e) { fail(call, e); }
        });
    }

    @PluginMethod
    public void poll(PluginCall call) {
        worker.execute(() -> {
            try { call.resolve(js(link.poll())); } catch (Exception e) { fail(call, e); }
        });
    }

    /** Find the computer and open the shop app from it in this window. */
    @PluginMethod
    public void open(PluginCall call) {
        worker.execute(() -> {
            try {
                JSONObject found = link.connect();
                String url = found.getString("url");
                getActivity().runOnUiThread(() -> {
                    ShopWebViewClient.allow(link, url);
                    android.webkit.WebView.clearClientCertPreferences(() -> bridge.getWebView().loadUrl(url));
                });
                call.resolve(js(found));
            } catch (Exception e) { fail(call, e); }
        });
    }

    @PluginMethod
    public void forget(PluginCall call) {
        link.forget();
        ShopWebViewClient.allow(null, null);
        call.resolve();
    }

    @PluginMethod
    public void addresses(PluginCall call) {
        JSObject out = new JSObject();
        out.put("addresses", new JSONArray(link.addresses()));
        call.resolve(out);
    }
}
