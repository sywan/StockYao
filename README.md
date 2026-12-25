# Stock Yao Scout · 妖股雷達 V0.65

Public browser DEMO: https://sywan.github.io/StockYao/

The browser runs the same Python research rules on fictional examples using WebAssembly. It does not download official market data or expose anyone’s database. Browser research stays in that browser.

Settings provides code-only downloads, checksum, Docker setup tools and bilingual Linux/macOS/Windows instructions. Mobile visitors can install the synthetic PWA from Settings (iOS/Android), read ./mobile.html, and use the cached examples offline after preparation; for actual on-phone market data install the standalone Android APK from https://sywan.github.io/StockYao/android.html, or install the full Docker app on a computer. Android downloads and analyses on-device without a remote backend.

Local startup: start Docker, copy `.env.example` to `.env`, then `docker compose up -d --build` in this folder. Open http://localhost:5173/. Persistent data stays on your own machine.

Build Pages: `npm ci --prefix frontend`, then `python3 scripts/build-public.py --output build/site`. GitHub Actions builds and deploys this artifact on pushes to main. No live data is included in the source or downloads.
