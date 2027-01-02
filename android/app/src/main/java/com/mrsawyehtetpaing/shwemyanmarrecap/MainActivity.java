package com.mrsawyehtetpaing.shwemyanmarrecap;

import android.app.Activity;
import android.content.ContentValues;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.provider.MediaStore;
import android.util.Base64;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebViewClient;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.OutputStream;

public class MainActivity extends Activity {
    private WebView webView;
    private ValueCallback<Uri[]> fileCallback;
    private static final int FILE_CHOOSER = 1001;

    private OutputStream downloadStream;
    private Uri downloadUri;
    private String downloadName;

    @Override protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        webView = new WebView(this);
        webView.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(webView);

        WebSettings s = webView.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(true);
        s.setAllowContentAccess(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setBuiltInZoomControls(false);
        s.setSupportZoom(false);

        webView.addJavascriptInterface(new Bridge(), "AndroidBridge");
        webView.addJavascriptInterface(new EdgeTtsBridge(this, webView), "EdgeTtsBridge");
        webView.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if ("shwe.local".equals(u.getHost())) {
                    try {
                        return new WebResourceResponse("text/html", "UTF-8",
                                getAssets().open("index.html"));
                    } catch (Exception e) { return null; }
                }
                return null;
            }
            @Override public void onPageFinished(WebView view, String url) {
                injectDownloadHook(view);
            }
        });
        webView.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback,
                                                       FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent intent = params.createIntent();
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                try {
                    startActivityForResult(Intent.createChooser(intent, "ဖိုင်ရွေးပါ"), FILE_CHOOSER);
                } catch (Exception e) {
                    fileCallback = null;
                    return false;
                }
                return true;
            }
        });
        webView.setDownloadListener((url, userAgent, contentDisposition, mimeType, contentLength) -> {
            if (url != null && (url.startsWith("http://") || url.startsWith("https://"))) {
                startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(url)));
            }
            // blob: downloads are handled by the injected JS hook via AndroidBridge.
        });

        if (savedInstanceState != null) webView.restoreState(savedInstanceState);
        else webView.loadUrl("https://shwe.local/index.html");
    }

    private void injectDownloadHook(WebView view) {
        String js = "(function(){if(window.__shweHook)return;window.__shweHook=1;"
            + "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[download]');"
            + "if(!a||!a.href||a.href.indexOf('blob:')!==0)return;e.preventDefault();"
            + "var name=a.download||'shwe-myanmar-output';"
            + "fetch(a.href).then(function(r){return r.blob();}).then(function(b){"
            + "var mime=b.type||'application/octet-stream';var CH=393216;var off=0;"
            + "if(!window.AndroidBridge.beginDownload(name,mime))return;"
            + "function next(){if(off>=b.size){window.AndroidBridge.finishDownload();return;}"
            + "var slice=b.slice(off,off+CH);off+=CH;var fr=new FileReader();"
            + "fr.onload=function(){var s=fr.result;var i=s.indexOf(',');"
            + "window.AndroidBridge.writeChunk(s.substring(i+1));next();};"
            + "fr.onerror=function(){window.AndroidBridge.failDownload();};"
            + "fr.readAsDataURL(slice);}next();"
            + "}).catch(function(){window.AndroidBridge.failDownload();});"
            + "},true);})();";
        view.evaluateJavascript(js, null);
    }

    public class Bridge {
        @JavascriptInterface public boolean beginDownload(String name, String mime) {
            try {
                downloadName = (name == null || name.trim().isEmpty()) ? "shwe-myanmar-output" : name.trim();
                if (Build.VERSION.SDK_INT >= 29) {
                    ContentValues cv = new ContentValues();
                    cv.put(MediaStore.Downloads.DISPLAY_NAME, downloadName);
                    cv.put(MediaStore.Downloads.MIME_TYPE, mime);
                    cv.put(MediaStore.Downloads.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/ShweMyanmarRecapStudio");
                    cv.put(MediaStore.Downloads.IS_PENDING, 1);
                    downloadUri = getContentResolver().insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, cv);
                    if (downloadUri == null) return false;
                    downloadStream = getContentResolver().openOutputStream(downloadUri);
                } else {
                    File dir = new File(Environment.getExternalStoragePublicDirectory(
                            Environment.DIRECTORY_DOWNLOADS), "ShweMyanmarRecapStudio");
                    if (!dir.exists()) dir.mkdirs();
                    File f = new File(dir, downloadName);
                    downloadUri = Uri.fromFile(f);
                    downloadStream = new FileOutputStream(f);
                }
                runOnUiThread(() -> Toast.makeText(MainActivity.this,
                        "Download သိမ်းနေပါတယ်…", Toast.LENGTH_SHORT).show());
                return downloadStream != null;
            } catch (Exception e) { return false; }
        }
        @JavascriptInterface public void writeChunk(String base64) {
            try {
                if (downloadStream != null && base64 != null)
                    downloadStream.write(Base64.decode(base64, Base64.DEFAULT));
            } catch (Exception ignored) { }
        }
        @JavascriptInterface public void finishDownload() {
            try {
                if (downloadStream != null) { downloadStream.flush(); downloadStream.close(); }
                if (Build.VERSION.SDK_INT >= 29 && downloadUri != null) {
                    ContentValues cv = new ContentValues();
                    cv.put(MediaStore.Downloads.IS_PENDING, 0);
                    getContentResolver().update(downloadUri, cv, null, null);
                }
            } catch (Exception ignored) { }
            downloadStream = null;
            runOnUiThread(() -> Toast.makeText(MainActivity.this,
                    "သိမ်းပြီးပါပြီ: Downloads/ShweMyanmarRecapStudio/" + downloadName,
                    Toast.LENGTH_LONG).show());
        }
        @JavascriptInterface public void failDownload() {
            try { if (downloadStream != null) downloadStream.close(); } catch (Exception ignored) { }
            downloadStream = null;
            runOnUiThread(() -> Toast.makeText(MainActivity.this,
                    "Download မအောင်မြင်ပါ", Toast.LENGTH_LONG).show());
        }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_CHOOSER && fileCallback != null) {
            Uri[] result = WebChromeClient.FileChooserParams.parseResult(resultCode, data);
            fileCallback.onReceiveValue(result);
            fileCallback = null;
        }
    }

    @Override public void onBackPressed() {
        if (webView != null && webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override protected void onSaveInstanceState(Bundle outState) {
        super.onSaveInstanceState(outState);
        if (webView != null) webView.saveState(outState);
    }

    @Override protected void onDestroy() {
        if (webView != null) { webView.destroy(); webView = null; }
        super.onDestroy();
    }
}
