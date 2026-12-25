# 變更紀錄

每個版本都固定回答三件事：規則有沒有變、舊局能不能續打、能不能退回上一版。
版本標籤與容器映像同名，更新方式見 [Docker 指南](docs/docker.md#更新與回復版本)。

## v0.2.0

第一個正式版本。

- **規則**：有變。西家的正花改為秋、菊，北家改為冬、竹。
- **舊局續打**：不能，請先打完再更新。更新前的牌局只能看摘要，不能重播。
- **退回上一版**：可以，更新前請保留舊映像。更新後開的局在舊版不能續打或重播。

### 新增

- 提供可直接下載的映像，支援 amd64 與 arm64（[#101](https://github.com/yuweiiihuang/mahjong16/pull/101)）。
- 進階電腦對手改為內建模型，不必另外設定（[#104](https://github.com/yuweiiihuang/mahjong16/pull/104)）。
- 通行碼連續猜錯 5 次後，全站要等 30 秒才能再試。已登入的人不受影響（[#99](https://github.com/yuweiiihuang/mahjong16/pull/99)）。

### 移除

- 原本的進階對手 MeowCaTS。自行建置進階映像的站主請改用標準映像，並從啟動指令拿掉
  `--meowcats-*` 參數，否則牌桌無法啟動（[#104](https://github.com/yuweiiihuang/mahjong16/pull/104)、[#105](https://github.com/yuweiiihuang/mahjong16/pull/105)）。

### 修正

- 竹和菊的正花對應的門風對調了，已改正（[#98](https://github.com/yuweiiihuang/mahjong16/pull/98)）。
- 多人房在伺服器重新啟動後可能停住，已改正（[#100](https://github.com/yuweiiihuang/mahjong16/pull/100)）。
- 朋友第一次開啟邀請網址時，輸入通行碼後會回到原本的房間（[#110](https://github.com/yuweiiihuang/mahjong16/pull/110)）。
- 用 Python 指定場規或計分表時，找不到檔案、格式錯誤或有不認得的項目會報錯，不再默默改用預設。
  複製 `custom.json` 修改的場規也會生效。網頁牌桌固定用預設場規，不受影響（[#108](https://github.com/yuweiiihuang/mahjong16/pull/108)）。
