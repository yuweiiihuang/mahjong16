# mahjong16 — 台灣 16 張麻將

![雙紅紅中與 mahjong16 字標](docs/brand-lockup.svg)

mahjong16 是可自行架設的台灣 16 張麻將網頁牌桌，單人可與三位電腦玩家對局，多人可透過網址邀請，
每桌最多四人，空位由電腦補上。

[線上遊玩](https://play.mahjong16.workers.dev)：單人對三位電腦玩家，免登入。

![單人練習的牌桌畫面](docs/table.webp)

- **網頁牌桌**：支援單人練習與多人連線，自動保存牌局。
- **規則引擎**：牌桌與電腦玩家共用，可透過 Python 獨立執行，用於麻將 AI 研究。
- **存取控管**：以 Docker 部署時使用共用通行碼，可選用個人帳號登入。

## 目錄

- [快速開始](#快速開始)
- [自行部署](docs/docker.md)
- [文件索引](docs/README.md)

## 快速開始

### 用 Docker 架設

安裝 Docker 後，下載設定檔。

```sh
git clone --branch v0.4.0 https://github.com/yuweiiihuang/mahjong16.git
cd mahjong16
```

在專案目錄外建立一個文字檔，寫入一行至少 16 字元的通行碼。
接著在專案目錄建立 `.env`，填入該檔案的絕對路徑。

```dotenv
MAHJONG_PASSWORD_FILE="/absolute/path/to/access-password.txt"
MAHJONG_IMAGE=ghcr.io/yuweiiihuang/mahjong16:v0.4.0
```

在原生 Linux 上，容器以 UID 10001 讀取通行碼檔，啟動前先設定權限。Docker Desktop 不需要這一步，
rootless Docker 的設定見 [Docker 牌桌指南](docs/docker.md#安裝與啟動)。

```sh
sudo chown 10001 /absolute/path/to/access-password.txt
sudo chmod 600 /absolute/path/to/access-password.txt
```

下載映像並啟動。

```sh
docker compose pull web
docker compose up -d --no-build --wait web
```

啟動後，在本機開啟 [http://localhost:8000](http://localhost:8000) 並輸入通行碼。

### 直接用 Python 執行

安裝 Python 3.13+ 和 `uv` 後，到專案根目錄執行下面兩行。

```bash
uv sync --locked
uv run --locked python -m app.web --port 8000
```

行牌和計分引擎用 Rust 寫成，第一次執行 `uv sync` 時會自動編譯。電腦沒有 Rust 時會自動下載，約占 500 MB。
另外需要 C 編譯工具，macOS 用 `xcode-select --install`，Debian 或 Ubuntu 用 `apt install build-essential`。
Windows 原生環境還沒測過。用 [Docker](docs/docker.md) 執行就不必準備這些。

啟動後，在本機開啟 [http://127.0.0.1:8000](http://127.0.0.1:8000)。此方式不需通行碼，只接受本機連線。

## 自行部署

版本選擇、更新與回復，以及牌譜的備份與還原，見 [Docker 牌桌指南](docs/docker.md)。
通行碼檔應只允許服務帳號讀取，牌譜資料庫應存放於持久化資料卷。

分享牌桌給外部使用者時，請用 HTTPS 並啟用存取驗證。如果想讓朋友用各自的帳號登入，
可以設定可信閘道。步驟見 [Pocket ID／Passkey 部署指南](docs/pocket-id.md)。

伺服器預設把私有牌譜存到 `data/hands.sqlite3`，也可以用 `--record-db` 指定位置。
每個服務實例各用一份資料庫。伺服器重啟或更新後，只要規則版本沒變，
牌局就可從網頁的牌局紀錄續局。規則版本改變後，舊牌局只能看摘要。多人房間超過一小時未活動即關閉，
之後僅可查閱紀錄，無法續局。

完整牌譜有暗牌和牌牆，只供管理者離線存取。執行 `python -m app.replay --help` 可查看如何查詢、
備份、離線驗證和匯出。詳見 [牌譜保存、續局與重播](docs/hand-recording.md)。

## 玩法與場規

進桌後可選單人練習。要跟朋友玩，就從「多人連線」開房，再把邀請網址傳給朋友。
選好手牌後按「出牌」或 Enter，也可以雙擊牌面。畫面會依牌局顯示可以選的吃、碰、槓、胡或過。
能胡卻選別的動作時，會先問你要不要[過水](docs/rules/pass-win.md)。

牌桌會自動補花，也會顯示聽牌提示、台數明細和四家點數結算。聽牌和過水的提示可以在設定裡關閉。按「下一局」會沿用累計點數，
並依牌局進度更新莊家和圈風。電腦上可直接玩，手機請橫放。瀏覽器須支援 WebGL。
開房及連線方式見 [多人連線](docs/multiplayer.md)。

共用引擎負責規則、反應判定和計分。網頁牌桌固定使用預設場規。
透過 Python 呼叫引擎時，可另行設定花牌、殘牌張數（固定或一槓一）、座次和計分，見[下一節](#開發與無介面引擎)。
結算以引擎和現行設定檔為準。台數說明見 [台灣麻將台數參考](docs/台灣麻將台數計算表.md)。

## 開發與無介面引擎

本專案持續維護以下兩個無介面入口。在原始碼目錄執行 `uv sync --locked` 後，
就能直接從 Python 跑牌局，無需啟動網頁服務或等待真人輸入。

- 跑單局用 `app.episode.HandEpisode`。用 `current()` 取得目前行動座位看得到的資訊和合法動作，
  再用 `act()` 驗證並執行動作。打完後用 `payments()` 取得四席收付。
- 跑多局或整將用 `app.session.SessionService`。傳入引擎、桌次管理、各座位策略和計分設定後，
  `run()` 會跑完對局並回傳逐局摘要。無介面呼叫可省略桌面、摘要和進度 adapter。

用相同的 seed 和場規可以重現同一個開局。`HandEpisode` 不擲骰，固定由東位開門。

```python
from app.episode import HandEpisode
from domain import Ruleset

episode = HandEpisode(seed=1234, rules=Ruleset(rule_profile="common"))
observation = episode.current()
```

用 `Ruleset.rule_profile` 選擇 `configs/rules/profiles/` 裡的場規，預設是 `common`，不玩花用 `no_flowers`。
計分表在 `configs/scoring/profiles/`。要用自己的表，可用 `Ruleset.scoring_overrides_path` 指定。
找不到檔案、JSON 格式錯誤、有不認得的項目，或場規的值不能用時會報錯，不會改用預設值。
台種的成立條件在 [`engine/`](engine/) 的 Rust 程式裡，改完執行 `uv sync --locked` 重新編譯。
修改計分時請在 `tests/scoring/cases.json` 補上牌例。

```bash
uv run --locked pytest -q
node --test tests/web/*.mjs
```

實際拖拉、WebGL 與手機觸控驗收見 [Web 測試指南](tests/web/README.md)。
模擬、效能及對局分析工具見 [scripts 指南](scripts/README.md)。

## 授權與問題回報

除另有標示外，程式與文件採 [MIT 授權](LICENSE)。
Three.js、SortableJS、牌面字型和維基教科書內容各有自己的授權，見
[第三方授權聲明](THIRD_PARTY_NOTICES.md)。
牌面從哪裡來、改過哪些地方，見 [SVG 來源](ui/web/assets/tiles/fonts/README.md)。
外部場規的來源與署名見 [台數計算表](docs/台灣麻將台數計算表.md#外部玩法參考與署名)。

一般問題請開 GitHub issue，附上程式版本、重現命令或步驟，以及預期和實際的結果。
如果是瀏覽器問題，也請附上裝置和版本。送出前請移除通行碼、Cookie 和私有牌譜。
安全性問題請透過 GitHub 的[私下回報表單](https://github.com/yuweiiihuang/mahjong16/security/advisories/new)提交，
內容僅回報者與維護者可見，請勿張貼於公開的 issue。
