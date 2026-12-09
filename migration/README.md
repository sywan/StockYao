# 已有 package？不必重新打包 / Have a package? No repacking needed

先開啟 [中英文安裝與更新手冊](index.html)，在頁面右上角選繁體中文或 English。

**主要流程在要安裝／更新的電腦進行：**

1. 解壓移機工具 ZIP。把選好的 `.tar.gz` 與同名 `.sha256` 放進 `StockYao-Migration` 工具資料夾，不解壓 `.tar.gz`。
2. 開啟 Docker Desktop，並在工具資料夾開啟 Terminal／PowerShell。
3. 在手冊選新安裝／程式更新／資料替換，填「套件檔名」和「App 安裝資料夾」。複製產生的一條指令執行即可。

**Have a prepared package?** Put it and its matching `.sha256` beside the extracted tools. Open Docker Desktop and a terminal in that tools folder. Use the bilingual guide to choose a task, enter the package filename and target app folder, then run its single generated command.

| 套件 / Package | 工作 / Task |
|---|---|
| full | 新安裝，連同已保存資料 / New installation with saved data |
| code | 新安裝，之後下載資料；或只更新既有程式 / Fresh install or code update preserving data |
| data | 已裝好程式後，備份並整份替換資料 / Back up and replace an existing app's saved data |

程式更新請填原 App 的安裝資料夾（內含 `compose.yaml`），不填工具資料夾。Data 是整份替換，不是合併，手冊會要求明確確認。可在手冊下載自己的操作檔，下次執行時不必重填路徑。

現成套件集中在 [`packages/index.html`](packages/index.html)（只存在原打包電腦，不提交 Git）。這些是時間點快照；修改手冊不需要重新製作大型資料包。小型工具 ZIP 可另行更新。

## 只有需要最新快照，才製作新套件 / Packaging is optional

在「來源電腦」使用手冊下方的「進階：製作新的套件」。這時才需要來源 App 目錄與輸出目錄。完成後把新套件和 `.sha256` 帶到另一台，從主要流程開始。不是在目的電腦再打包一次。

進階技術、resume／rollback、舊版套件相容性等，集中在手冊可展開的「遇到問題時」區域。核心腳本與資料保護方式未因這次手冊調整而改變。Windows 尚未在實體主機完整實測。
