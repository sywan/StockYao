# StockYao Android standalone

The APK embeds the React UI, Python 3.11 research/download modules and SQLite. A private JavaScript bridge dispatches API requests inside the process; it does not start an HTTP server or require Docker. All official download adapters retain TLS verification, pacing and source errors. New installs contain no LIVE database or personal research. Defaults use the short-term price-first criteria; saved user criteria are retained on updates.

User guide: https://sywan.github.io/StockYao/android.html

Requirements: Android 7+, arm64-v8a or x86_64, current Android System WebView/Chrome (110+). Keep foreground during large downloads. Process death marks incomplete jobs interrupted at the next engine startup. Android private app storage holds the database. Backup uses SQLite's snapshot API and Android's document picker; no automatic cloud upload or one-tap restore is provided.

## Maintainer build and release

1. CI builds with JDK 17, Gradle 8.13 and Chaquopy 17.2.0 after `npm ci --prefix frontend` and `python3 scripts/build-android-assets.py`.
2. The Android workflow verifies the native engine in an emulator, including official LIVE snapshots, synthetic A/B/C rule cases (kept separate), chart data, local backup and UI startup. A failed run is never promoted by the signing helper.
3. Sync the audited public source to sywan/StockYao, then run `python3 scripts/android/publish-apk.py RUN_ID` against a successful build (default source repository is the private original).
4. This uses an official Temurin JDK Docker image only on the release maintainer's computer to sign the APK. Friends do not need Docker. The signing key/password remain in the ignored `.android-signing/` directory, never uploaded to GitHub. Securely back up that directory; losing the key prevents compatible updates. Never recreate a key for an already published app.
5. Commit the generated `frontend/public/android-release.json`, sync the public site again and verify the actual download/checksum/guide. Rebuild local Docker per the parent release workflow.

Do not include Android build outputs, local.properties, .gradle/, signing keys, phone databases or screenshots of personal data in source mirrors. Release APKs belong in GitHub Releases, not Git history. Incrementing version codes are generated from UTC epoch minutes. Keep package ID and signing key stable for updates.
