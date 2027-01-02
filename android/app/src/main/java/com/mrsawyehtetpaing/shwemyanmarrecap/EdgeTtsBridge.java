package com.mrsawyehtetpaing.shwemyanmarrecap;

import android.app.Activity;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;
import java.util.Map;
import java.util.TimeZone;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;
import okhttp3.WebSocket;
import okhttp3.WebSocketListener;
import okio.ByteString;

/** Native Edge Read Aloud TTS bridge: proper headers a WebView cannot set. */
public class EdgeTtsBridge {
    private static final String TOKEN = "6A5AA1D4EAFF4E9FB37E23D68491D6F4";
    private static final String VERSION = "143.0.3650.75";
    private static final String MAJOR = "143";
    private final Activity activity;
    private final WebView webView;
    private final OkHttpClient client = new OkHttpClient.Builder()
            .connectTimeout(15, TimeUnit.SECONDS)
            .readTimeout(60, TimeUnit.SECONDS)
            .pingInterval(20, TimeUnit.SECONDS)
            .build();
    private final Map<String, WebSocket> sockets = new ConcurrentHashMap<>();
    private final Map<String, Boolean> done = new ConcurrentHashMap<>();

    public EdgeTtsBridge(Activity activity, WebView webView) {
        this.activity = activity;
        this.webView = webView;
    }

    @JavascriptInterface public String isAvailable() { return "1"; }

    @JavascriptInterface public void cancel(String requestId) {
        WebSocket ws = sockets.remove(requestId);
        done.put(requestId, true);
        if (ws != null) ws.cancel();
    }

    @JavascriptInterface public void synthesize(String requestId, String json) {
        attempt(requestId, json, false);
    }

    private void attempt(String requestId, String json, boolean retried) {
        final long started = System.currentTimeMillis();
        try {
            JSONObject o = new JSONObject(json == null ? "{}" : json);
            String text = o.optString("text", "");
            String voice = o.optString("voice", "my-MM-ThihaNeural");
            String rate = o.optString("rate", "+0%");
            String pitch = o.optString("pitch", "+0Hz");
            String ssml = o.optString("ssml", "");
            if (ssml.isEmpty()) {
                ssml = "<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='my-MM'>"
                        + "<voice name='" + esc(voice) + "'><prosody pitch='" + esc(pitch)
                        + "' rate='" + esc(rate) + "' volume='+0%'>" + esc(text)
                        + "</prosody></voice></speak>";
            }
            String connId = UUID.randomUUID().toString().replace("-", "");
            String url = "wss://speech.platform.bing.com/consumer/speech/synthesize/readaloud/edge/v1"
                    + "?TrustedClientToken=" + TOKEN + "&ConnectionId=" + connId
                    + "&Sec-MS-GEC=" + EdgeGec.generateNow(TOKEN) + "&Sec-MS-GEC-Version=2-" + VERSION;
            Request req = new Request.Builder().url(url)
                    .header("Pragma", "no-cache")
                    .header("Cache-Control", "no-cache")
                    .header("Origin", "chrome-extension://jdiccldimpdaibmpdkjnbmckianbfold")
                    .header("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                            + " (KHTML, like Gecko) Chrome/" + MAJOR + ".0.0.0 Safari/537.36 Edg/" + MAJOR + ".0.0.0")
                    .header("Accept-Encoding", "gzip, deflate, br, zstd")
                    .header("Accept-Language", "en-US,en;q=0.9")
                    .header("Cookie", "muid=" + muid() + ";")
                    .build();
            final String finalSsml = ssml;
            final ByteArrayOutputStream audio = new ByteArrayOutputStream();
            final boolean[] opened = {false};
            WebSocket ws = client.newWebSocket(req, new WebSocketListener() {
                @Override public void onOpen(WebSocket webSocket, Response response) {
                    opened[0] = true;
                    String ts = dateString();
                    webSocket.send("X-Timestamp:" + ts + "\r\n"
                            + "Content-Type:application/json; charset=utf-8\r\n"
                            + "Path:speech.config\r\n\r\n"
                            + "{\"context\":{\"synthesis\":{\"audio\":{\"metadataoptions\":{"
                            + "\"sentenceBoundaryEnabled\":\"true\",\"wordBoundaryEnabled\":\"false\"},"
                            + "\"outputFormat\":\"audio-24khz-48kbitrate-mono-mp3\"}}}}\r\n");
                    webSocket.send("X-RequestId:" + UUID.randomUUID().toString().replace("-", "") + "\r\n"
                            + "Content-Type:application/ssml+xml\r\n"
                            + "X-Timestamp:" + ts + "Z\r\n"
                            + "Path:ssml\r\n\r\n" + finalSsml);
                }
                @Override public void onMessage(WebSocket webSocket, String textMsg) {
                    if (textMsg.contains("Path:turn.end")) {
                        finish(requestId, audio, started, opened[0], webSocket);
                    }
                }
                @Override public void onMessage(WebSocket webSocket, ByteString bytes) {
                    byte[] data = bytes.toByteArray();
                    if (data.length < 2) return;
                    int headerLen = ((data[0] & 0xff) << 8) | (data[1] & 0xff);
                    int start = 2 + headerLen;
                    if (start > data.length) return;
                    String header = new String(data, 2, Math.min(headerLen, data.length - 2), StandardCharsets.UTF_8);
                    if (!header.contains("Path:audio")) return;
                    synchronized (audio) { audio.write(data, start, data.length - start); }
                }
                @Override public void onClosing(WebSocket webSocket, int code, String reason) {
                    webSocket.close(code, reason);
                    if (audio.size() > 0) finish(requestId, audio, started, opened[0], webSocket);
                    else fail(requestId, "Edge closed code=" + code + " reason=" + reason
                            + " opened=" + opened[0] + " ms=" + (System.currentTimeMillis() - started));
                }
                @Override public void onFailure(WebSocket webSocket, Throwable t, Response response) {
                    int code = response != null ? response.code() : -1;
                    if (code == 403 && !retried && audio.size() == 0 && response != null) {
                        String date = response.header("Date");
                        if (date != null) {
                            try {
                                SimpleDateFormat df = new SimpleDateFormat("EEE, dd MMM yyyy HH:mm:ss zzz", Locale.US);
                                df.setTimeZone(TimeZone.getTimeZone("UTC"));
                                long serverSec = df.parse(date).getTime() / 1000L;
                                long clientSec = System.currentTimeMillis() / 1000L + EdgeGec.clockSkewSeconds;
                                EdgeGec.clockSkewSeconds += (serverSec - clientSec);
                                sockets.remove(requestId);
                                attempt(requestId, json, true);
                                return;
                            } catch (Exception ignored) { }
                        }
                    }
                    if (audio.size() > 0) { finish(requestId, audio, started, opened[0], webSocket); return; }
                    fail(requestId, "Edge failure http=" + code + " opened=" + opened[0]
                            + " ms=" + (System.currentTimeMillis() - started) + " " + t.getMessage());
                }
            });
            sockets.put(requestId, ws);
            // Timeout watchdog
            new Thread(() -> {
                try { Thread.sleep(60000); } catch (InterruptedException ignored) { }
                if (!Boolean.TRUE.equals(done.get(requestId))) {
                    WebSocket s = sockets.remove(requestId);
                    if (s != null) s.cancel();
                    fail(requestId, "Edge timeout opened=" + opened[0] + " ms=60000");
                }
            }).start();
        } catch (Exception e) {
            fail(requestId, "Edge bridge error: " + e.getMessage());
        }
    }

    private void finish(String id, ByteArrayOutputStream audio, long started, boolean opened, WebSocket ws) {
        if (Boolean.TRUE.equals(done.put(id, true))) return;
        sockets.remove(id);
        try { ws.close(1000, "done"); } catch (Exception ignored) { }
        byte[] bytes;
        synchronized (audio) { bytes = audio.toByteArray(); }
        if (bytes.length == 0) { done.remove(id); fail(id, "Edge no audio opened=" + opened); return; }
        String b64 = Base64.encodeToString(bytes, Base64.NO_WRAP);
        callback(id, true, b64, "native opened=" + opened + " bytes=" + bytes.length
                + " ms=" + (System.currentTimeMillis() - started));
    }

    private void fail(String id, String error) {
        if (Boolean.TRUE.equals(done.put(id, true))) return;
        sockets.remove(id);
        callback(id, false, error, error);
    }

    private void callback(String id, boolean ok, String payload, String diagnostic) {
        String js = "window.__edgeTtsCallback&&window.__edgeTtsCallback("
                + JSONObject.quote(id) + "," + ok + "," + JSONObject.quote(payload)
                + "," + JSONObject.quote(diagnostic) + ");";
        activity.runOnUiThread(() -> webView.evaluateJavascript(js, null));
    }

    private static String esc(String s) {
        return s == null ? "" : s.replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("'", "&apos;").replace("\"", "&quot;");
    }

    private static String muid() {
        byte[] b = new byte[16];
        new SecureRandom().nextBytes(b);
        StringBuilder sb = new StringBuilder();
        for (byte x : b) sb.append(String.format("%02X", x));
        return sb.toString();
    }


    private static String dateString() {
        SimpleDateFormat f = new SimpleDateFormat("EEE MMM dd yyyy HH:mm:ss", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("UTC"));
        return f.format(new Date()) + " GMT+0000 (Coordinated Universal Time)";
    }
}
