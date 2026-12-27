# mahjong16 文件

從 [專案 README](../README.md) 看快速開始與無介面引擎入口。

## 遊玩與自架

| 想做的事 | 文件 |
| --- | --- |
| 自架牌桌、更新版本、備份或還原牌譜 | [Docker Compose](docker.md) |
| 讓朋友用各自的帳號登入 | [Pocket ID／Passkey](pocket-id.md) |
| 開房、邀請、加入或重連 | [多人連線](multiplayer.md) |
| 查對局紀錄、續局、重播或離線匯出 | [牌譜指南](hand-recording.md) |
| 查預設台數與支援的計分設定 | [台數計算表](台灣麻將台數計算表.md) |
| 查本專案採用的行牌與結算規則及出處 | [場規規格](rules/README.md) |

## 進階部署與維護

| 想做的事 | 文件 |
| --- | --- |
| 做出不需伺服器的單人版，並放上網站 | [單人靜態版](../solo/README.md) |
| 使用共用帳密驗證 | [Authelia 閘道](gateway.md) |
| 了解或更換進階電腦對手 | [進階電腦對手](advanced-ai.md) |
| 發布新版本 | [發布版本](release.md) |
| 查帳號與玩家 ID 的設計決策 | [身分架構決策](adr/0001-account-player-identity.md) |
| 驗收桌面、手機橫向與瀏覽器操作 | [Web 測試指南](../tests/web/README.md) |

## 程式結構

網頁牌桌和無介面入口共用同一套規則引擎與電腦玩家。

```mermaid
flowchart TD
    browser["瀏覽器畫面<br>ui/web"] --> web["牌桌伺服器與多人房<br>app/web.py、app/web_rooms.py"]
    headless["無介面入口與模擬工具<br>app/episode.py、app/session、scripts"] --> domain
    headless --> bots
    web --> domain["牌局介面與牌桌設定<br>domain"]
    domain --> engine["行牌、計台、收付與場規檢查（Rust）<br>engine"]
    web --> bots["電腦玩家<br>bots"]
    solo["瀏覽器內的單人牌桌<br>solo"] --> engine
    browser --> solo
    web --> store["牌譜保存<br>app/hand_store.py，SQLite"]
```

場規與計分表的設定檔在 `configs/`。參與開發見 [CONTRIBUTING.md](../CONTRIBUTING.md)，
領域用語見 [GLOSSARY.md](../GLOSSARY.md)。
