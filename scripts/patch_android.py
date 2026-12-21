"""
Applies Android customizations to the Capacitor-generated Android project:
1. Adds INTERNET / cleartext HTTP traffic support (for connecting to local LAN Python backend)
2. Adds ACTION_SEND intent-filter so OmniPull appears in the Android Share Sheet
3. Updates MainActivity.java to forward shared URLs/text to the WebView via `omnipull:shared-url` event
4. Updates app display name and theme colors cleanly
"""

from __future__ import annotations

import re
from pathlib import Path

ANDROID_DIR = Path(__file__).resolve().parent.parent / "frontend" / "android"
MANIFEST_PATH = ANDROID_DIR / "app" / "src" / "main" / "AndroidManifest.xml"
MAIN_ACTIVITY_PATH = (
    ANDROID_DIR
    / "app"
    / "src"
    / "main"
    / "java"
    / "com"
    / "omnipull"
    / "downloader"
    / "MainActivity.java"
)

SEND_INTENT_FILTER = """
            <intent-filter>
                <action android:name="android.intent.action.SEND" />
                <category android:name="android.intent.category.DEFAULT" />
                <data android:mimeType="text/plain" />
            </intent-filter>
"""

MAIN_ACTIVITY_JAVA = """package com.omnipull.downloader;

import android.content.Intent;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;
import org.json.JSONObject;

public class MainActivity extends BridgeActivity {
    public static final int REQ_CAPTURE_WEBVIEW = 4041;
    private String pendingSharedText = null;
    private String pendingCapturedJson = null;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        captureShareIntent(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        captureShareIntent(intent);
        dispatchPendingShare();
    }

    @Override
    public void onStart() {
        super.onStart();
        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge().getWebView().addJavascriptInterface(new OmniPullBridge(), "OmniPullNative");
            if (pendingSharedText != null) {
                getBridge().getWebView().postDelayed(this::dispatchPendingShare, 900);
            }
            if (pendingCapturedJson != null) {
                getBridge().getWebView().postDelayed(this::dispatchPendingCaptured, 400);
            }
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_CAPTURE_WEBVIEW && resultCode == RESULT_OK && data != null) {
            String json = data.getStringExtra(WebViewCaptureActivity.EXTRA_RESULT_JSON);
            if (json != null && !json.trim().isEmpty()) {
                pendingCapturedJson = json;
                dispatchPendingCaptured();
            }
        }
    }

    private void captureShareIntent(Intent intent) {
        if (intent == null) return;
        String action = intent.getAction();
        String type = intent.getType();
        if (Intent.ACTION_SEND.equals(action) && type != null && type.startsWith("text/")) {
            String shared = intent.getStringExtra(Intent.EXTRA_TEXT);
            if (shared != null && !shared.trim().isEmpty()) {
                pendingSharedText = shared.trim();
            }
        }
    }

    private void dispatchPendingShare() {
        if (pendingSharedText == null || getBridge() == null) return;
        final WebView webView = getBridge().getWebView();
        if (webView == null) return;

        final String quotedText = JSONObject.quote(pendingSharedText);
        final String js = "window.dispatchEvent(new CustomEvent('omnipull:shared-url', { detail: { text: "
                + quotedText + " } }));";

        webView.post(() -> {
            webView.evaluateJavascript(js, null);
            pendingSharedText = null;
        });
    }

    private void dispatchPendingCaptured() {
        if (pendingCapturedJson == null || getBridge() == null) return;
        final WebView webView = getBridge().getWebView();
        if (webView == null) return;

        final String quoted = JSONObject.quote(pendingCapturedJson);
        final String js = "window.dispatchEvent(new CustomEvent('omnipull:captured-media', { detail: { json: "
                + quoted + " } }));";

        webView.post(() -> {
            webView.evaluateJavascript(js, null);
            pendingCapturedJson = null;
        });
    }

    private class OmniPullBridge {
        @JavascriptInterface
        public void openCaptureWebView(final String url) {
            runOnUiThread(() -> {
                Intent intent = new Intent(MainActivity.this, WebViewCaptureActivity.class);
                intent.putExtra(WebViewCaptureActivity.EXTRA_URL, url);
                startActivityForResult(intent, REQ_CAPTURE_WEBVIEW);
            });
        }
    }
}
"""

CAPTURE_ACTIVITY_PATH = (
    ANDROID_DIR
    / "app"
    / "src"
    / "main"
    / "java"
    / "com"
    / "omnipull"
    / "downloader"
    / "WebViewCaptureActivity.java"
)

CAPTURE_ACTIVITY_JAVA = """package com.omnipull.downloader;

import android.app.Activity;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import org.json.JSONTokener;

public class WebViewCaptureActivity extends Activity {
    public static final String EXTRA_URL = "capture_url";
    public static final String EXTRA_RESULT_JSON = "capture_result_json";

    private WebView webView;
    private String initialUrl;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        initialUrl = getIntent().getStringExtra(EXTRA_URL);
        if (initialUrl == null || initialUrl.trim().isEmpty()) {
            finish();
            return;
        }

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#0b0f19"));

        // Top bar
        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(24, 24, 24, 24);
        bar.setBackgroundColor(Color.parseColor("#111623"));

        TextView title = new TextView(this);
        title.setText("Aguarde carregar e capture");
        title.setTextColor(Color.WHITE);
        title.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        LinearLayout.LayoutParams titleLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        title.setLayoutParams(titleLp);

        Button captureBtn = new Button(this);
        captureBtn.setText("Capturar");
        captureBtn.setAllCaps(false);
        captureBtn.setTextColor(Color.WHITE);
        captureBtn.setBackgroundColor(Color.parseColor("#4f46e5"));
        captureBtn.setOnClickListener(v -> runCaptureJs());

        Button closeBtn = new Button(this);
        closeBtn.setText("Fechar");
        closeBtn.setAllCaps(false);
        closeBtn.setTextColor(Color.LTGRAY);
        closeBtn.setBackgroundColor(Color.TRANSPARENT);
        closeBtn.setOnClickListener(v -> finish());

        bar.addView(title);
        bar.addView(captureBtn);
        bar.addView(closeBtn);

        webView = new WebView(this);
        LinearLayout.LayoutParams webLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        webView.setLayoutParams(webLp);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setUserAgentString("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36");
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, true);

        webView.setWebViewClient(new WebViewClient());
        webView.setWebChromeClient(new WebChromeClient());
        webView.loadUrl(initialUrl);

        root.addView(bar);
        root.addView(webView);
        setContentView(root);
    }

    private void runCaptureJs() {
        String js = "(function(){"
                + "var seen={}; var items=[];"
                + "function add(url,type,w,h,alt){"
                + "  if(!url||url.indexOf('data:')===0||url.indexOf('blob:')===0) return;"
                + "  var key=url.split('?')[0];"
                + "  if(seen[key]) return;"
                + "  seen[key]=true;"
                + "  items.push({url:url,type:type,width:w||0,height:h||0,title:(alt||'').slice(0,80)});"
                + "}"
                + "document.querySelectorAll('video').forEach(function(v){"
                + "  add(v.currentSrc||v.src,'video',v.videoWidth,v.videoHeight,document.title);"
                + "  v.querySelectorAll('source').forEach(function(s){ add(s.src,'video',v.videoWidth,v.videoHeight,document.title); });"
                + "});"
                + "function bestFromSrcset(ss){"
                + "  if(!ss) return null;"
                + "  var bestUrl=null; var bestScore=-1;"
                + "  ss.split(',').forEach(function(part){"
                + "    var toks=part.trim().split(/\\s+/);"
                + "    if(!toks[0]||toks[0].indexOf('data:')===0) return;"
                + "    var sc=0;"
                + "    if(toks[1]){"
                + "      var m=toks[1].match(/^(\\\\d+(?:\\\\.\\\\d+)?)(w|x)$/i);"
                + "      if(m) sc=m[2].toLowerCase()==='w'?parseFloat(m[1]):parseFloat(m[1])*1000;"
                + "    }"
                + "    if(sc>=bestScore){bestScore=sc; bestUrl=toks[0];}"
                + "  });"
                + "  return bestUrl;"
                + "}"
                + "document.querySelectorAll('img').forEach(function(img){"
                + "  var w=img.naturalWidth||img.width||0; var h=img.naturalHeight||img.height||0;"
                + "  if(Math.max(w,h)>0 && Math.max(w,h)<180) return;"
                + "  var ss=img.getAttribute('srcset')||img.getAttribute('data-srcset')||'';"
                + "  var src=bestFromSrcset(ss)||img.currentSrc||img.getAttribute('data-src')||img.src;"
                + "  if(src && src.indexOf('.svg')===-1) add(src,'image',w,h,img.alt||document.title);"
                + "});"
                + "return JSON.stringify({url:location.href,title:document.title||'Captura WebView',items:items});"
                + "})()";

        webView.evaluateJavascript(js, value -> {
            try {
                Object parsed = new JSONTokener(value).nextValue();
                String json = parsed instanceof String ? (String) parsed : String.valueOf(parsed);
                Intent data = new Intent();
                data.putExtra(EXTRA_RESULT_JSON, json);
                setResult(RESULT_OK, data);
                finish();
            } catch (Exception e) {
                finish();
            }
        });
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }
}
"""


def patch_manifest() -> None:
    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"AndroidManifest.xml not found at {MANIFEST_PATH}")

    xml = MANIFEST_PATH.read_text(encoding="utf-8")

    # Enable cleartext traffic for LAN backend (http://192.168.x.x:8000)
    if "android:usesCleartextTraffic" not in xml:
        xml = xml.replace("<application", '<application android:usesCleartextTraffic="true"', 1)
    else:
        xml = re.sub(
            r'android:usesCleartextTraffic="[^"]*"',
            'android:usesCleartextTraffic="true"',
            xml,
        )

    # Ensure permissions
    perms = [
        '    <uses-permission android:name="android.permission.INTERNET" />',
        '    <uses-permission android:name="android.permission.READ_MEDIA_IMAGES" />',
        '    <uses-permission android:name="android.permission.READ_MEDIA_VIDEO" />',
        '    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="29" />',
        '    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32" />',
    ]
    for perm in perms:
        perm_name = re.search(r'android:name="([^"]+)"', perm).group(1)
        if perm_name not in xml:
            xml = xml.replace("</manifest>", f"{perm}\n</manifest>")

    # Ensure ACTION_SEND intent-filter inside MainActivity
    if "android.intent.action.SEND" not in xml:
        xml = xml.replace("</activity>", f"{SEND_INTENT_FILTER}        </activity>", 1)

    # Register WebViewCaptureActivity inside <application>
    if "WebViewCaptureActivity" not in xml:
        capture_act = (
            '        <activity android:name=".WebViewCaptureActivity" '
            'android:exported="false" android:theme="@android:style/Theme.NoTitleBar" />\n    </application>'
        )
        xml = xml.replace("</application>", capture_act, 1)

    MANIFEST_PATH.write_text(xml, encoding="utf-8")
    print(f"Patched {MANIFEST_PATH}")


def patch_main_activity() -> None:
    MAIN_ACTIVITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAIN_ACTIVITY_PATH.write_text(MAIN_ACTIVITY_JAVA, encoding="utf-8")
    print(f"Wrote {MAIN_ACTIVITY_PATH}")
    CAPTURE_ACTIVITY_PATH.write_text(CAPTURE_ACTIVITY_JAVA, encoding="utf-8")
    print(f"Wrote {CAPTURE_ACTIVITY_PATH}")


if __name__ == "__main__":
    patch_manifest()
    patch_main_activity()
    print("Android Share Sheet patch applied successfully!")
