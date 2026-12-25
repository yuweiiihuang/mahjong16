# 變更紀錄

每個版本都固定回答三件事：規則有沒有變、舊局能不能續打、能不能退回上一版。
版本標籤與容器映像同名，更新方式見 [Docker 指南](docs/docker.md#更新與回復版本)。

## v0.2.0

第一個正式發布的版本。以下是和先前從原始碼自行建置的版本相比的改變。

- **規則**：有變。北家的正花改為冬、竹，西家改為秋、菊。
- **舊局續打**：不能。更新前打到一半的對局無法接續，請先打完再更新。更新前的牌局都只能看摘要，不能重播。
- **退回上一版**：可以，但要留著舊映像，因為以前沒有發布過映像，無法重新下載。牌譜格式沒變，換回舊映像即可。
  更新後開的局在舊版不能續打，也不能重播，進階電腦的強度會顯示為未知。

### 新增

- 提供可直接下載的映像，支援 amd64 與 arm64，不必自己建置。安裝時在 `.env` 的 `MAHJONG_IMAGE`
  指定版本，不會自動更新（[#101](https://github.com/yuweiiihuang/mahjong16/pull/101)）。
- 進階電腦對手改為內建模型，標準映像就能使用，不必另外設定。它以胡牌為目標，不看台數，也不宣告聽牌。
  牌譜會記錄模型名稱和版本（[#104](https://github.com/yuweiiihuang/mahjong16/pull/104)）。
- 通行碼連續猜錯 5 次後，要等 30 秒才能再試。次數由全站共用，等待期間輸入正確的通行碼也會被擋下，
  已登入的人不受影響（[#99](https://github.com/yuweiiihuang/mahjong16/pull/99)）。

### 移除

- 原本的進階對手 MeowCaTS，包含 Docker 的 `advanced` target、`deploy/meowcats/compose.yaml` 和
  `--meowcats-*` 參數。用過的站主請改用標準映像。啟動指令若還有 `--meowcats-*` 參數，牌桌會無法啟動，請先拿掉。
  以前和 MeowCaTS 對打的牌譜仍顯示為進階（[#104](https://github.com/yuweiiihuang/mahjong16/pull/104)、[#105](https://github.com/yuweiiihuang/mahjong16/pull/105)）。

### 修正

- 竹和菊的正花對應的門風對調了，已改正（[#98](https://github.com/yuweiiihuang/mahjong16/pull/98)）。
- 多人房在伺服器重新啟動後，若有人只剩「過」可選，牌局會停住，現在會自動補上（[#100](https://github.com/yuweiiihuang/mahjong16/pull/100)）。
