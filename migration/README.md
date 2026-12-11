# 已有 package？不必重新打包 / Have a package? No repacking needed

先開啟 [中英文安裝與更新手冊](index.html)，在頁面右上角選繁體中文或 English。

**主要流程在要安裝／更新的電腦進行：**

1. 下載最新版移機工具 ZIP 並解壓。把選好的 `.tar.gz` 與同名 `.tar.gz.sha256` 放進 `StockYao-Migration` 工具資料夾，不解壓 `.tar.gz`。舊的 full／data 套件不必重打包。
2. 開啟 Docker Desktop，並在工具資料夾開啟 Terminal／PowerShell。
3. 在手冊選新安裝／程式更新／資料替換，填「套件檔名」和「App 安裝資料夾」。複製產生的一條指令執行即可。

**Have a prepared package?** Put it and its matching `.sha256` beside the extracted tools. Open Docker Desktop and a terminal in that tools folder. Use the bilingual guide to choose a task, enter the package filename and target app folder, then run its single generated command.

| 套件 / Package | 工作 / Task |
|---|---|
| full | 新安裝，連同已保存資料 / New installation with saved data |
| code | 新安裝，之後下載資料；或只更新既有程式 / Fresh install or code update preserving data |
| data | 已裝好程式後，備份並整份替換資料 / Back up and replace an existing app's saved data |

新安裝請填 **App 專用、全新空資料夾**，例如 `D:\Apps\StockYao`；`D:\Apps` 只是父資料夾，工具不會自動替您建立 `StockYao` 子資料夾。程式更新請填原 App 的安裝資料夾（內含 `compose.yaml`），不填工具資料夾。Data 是整份替換，不是合併，手冊會要求明確確認。可在手冊下載自己的操作檔，下次執行時不必重填路徑。

Windows 工具會先顯示實際套件及 checksum 路徑，再確認 Docker 容器內是否都看得見。若曾用舊工具安裝失敗，先檢查原目的地是否留下 `data/backups/migration-*/incoming`；不要直接刪除可能含有原資料的目錄，可選新的空 App 資料夾重新安裝。新版在套件驗證失敗時會清理本次建立的暫存檔。

現成套件集中在 [`packages/index.html`](packages/index.html)（只存在原打包電腦，不提交 Git）。這些是時間點快照；修改手冊不需要重新製作大型資料包。小型工具 ZIP 可另行更新。

## 只有需要最新快照，才製作新套件 / Packaging is optional

在「來源電腦」使用手冊下方的「進階：製作新的套件」。這時才需要來源 App 目錄與輸出目錄。完成後把新套件和 `.sha256` 帶到另一台，從主要流程開始。不是在目的電腦再打包一次。

進階技術、resume／rollback、舊版套件相容性等，集中在手冊可展開的「遇到問題時」區域。SHA-256 與資料完整性校驗仍維持啟用。Windows 尚未在實體主機完整實測。
