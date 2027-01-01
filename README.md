# ရွှေမြန်မာ Recap Studio

Burmese movie recap studio.

- `web/index.html` — mobile web app (v1.2.1), run in browser / add to home screen.
- `python/movie_recap.py` — single-file Python studio.

API keys are entered by each user in the app and stored only on their device/browser when remember is enabled. Never commit API keys.

## Android APK
- `android/` — native WebView Android app (package `com.mrsawyehtetpaing.shwemyanmarrecap`).
- GitHub Actions **Build APK** produces installable debug APK artifact `shwe-myanmar-recap-studio-apk`.
- Debug APK is for testing; allow "Install unknown apps" on the phone. Not a Play Store signed release.
