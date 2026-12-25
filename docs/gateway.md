# Authelia 共用帳密閘道

這是使用 Caddy 與 Authelia 的共用帳密入口。需要每人各自的帳號時，改用 [Pocket ID](pocket-id.md)。
基本自架見 [Docker Compose](docker.md)。

只有 Caddy 的入口映射到主機 loopback。Caddy 會在登入後提供牌桌的後端憑證，
牌桌仍會檢查座位與操作權限。Authelia 驗證失敗或服務故障時，閘道拒絕存取。
請保護私有設定中的後端通行碼和 Authelia 金鑰。

## 隔離測試

先啟動 Docker 引擎，在專案目錄執行 `uv sync --locked`。測試使用獨立的設定與資料卷。
預先準備 [Compose 指定的 Caddy 映像](../deploy/gateway/compose.yaml)，並用 `MAHJONG_IMAGE`
指定本機已建置的牌桌映像。

```sh
uv run --locked python tests/web/gateway_smoke.py
uv run --locked python tests/web/gateway_smoke.py --funnel
```

測試涵蓋匿名存取、偽造標頭、登入、基本房間操作與驗證故障。第一條用短期測試憑證，
第二條測試 Funnel 的本機 HTTP 入口。正式 HTTPS 請驗證有效的憑證。
Windows 的測試目錄位於 `MAHJONG_DEPLOY_ROOT`，預設為 `C:\ProgramData\mahjong16`，
並沿用服務使用者與 SYSTEM 的專用 ACL。

## 用 Tailscale Funnel 對外分享

Tailscale Funnel 在外側提供 HTTPS，轉發到主機 loopback 的閘道。
[官方 Funnel 指令](https://tailscale.com/docs/reference/tailscale-cli/funnel)

以下用 shell 操作，PowerShell 改用 `$env:` 設定變數。在專案目錄執行 `uv sync --locked`，備妥 Linux 容器模式的 Docker 引擎和專案外的
私有設定父目錄，並切到要部署的[版本](docker.md#安裝與啟動)。將網址與路徑改為實際值，設定目錄須尚未建立。

```sh
export MAHJONG_IMAGE=ghcr.io/yuweiiihuang/mahjong16:v0.2.0
docker pull "$MAHJONG_IMAGE"
export MAHJONG_GATEWAY_HOST=<host>.<tailnet>.ts.net
export MAHJONG_GATEWAY_CONFIG=/absolute/path/to/gateway-private
export MAHJONG_GATEWAY_PORT=8003
uv run --locked python deploy/gateway/configure.py --output "$MAHJONG_GATEWAY_CONFIG" --url "https://$MAHJONG_GATEWAY_HOST" --user friend
```

原生 Linux 上，容器以 UID 10001 執行，讀不到剛建立的私有設定。啟動前只開放容器要讀的三個檔案，
`login.txt` 等其他檔案維持只有你能讀。不要把整個目錄設成所有人可讀。

```sh
cd "$MAHJONG_GATEWAY_CONFIG"
sudo chgrp 10001 backend-password.txt configuration.yml users.yml
chmod 640 backend-password.txt configuration.yml users.yml
cd -
```

若用 rootless Docker 或啟用了 UID 映射，改用映射後的主機 GID。Docker Desktop 不需要這一步。

這個 Compose project 使用自己的牌譜卷。要沿用其他部署的牌譜，在第一次啟動前把備份還原進
這個 project 的空牌譜卷：`web` 啟動時就會建立資料庫，之後的還原會拒絕覆寫。先停掉原本的牌桌再做最後一次備份，步驟見
[正式改用還原的牌桌](docker.md#正式改用還原的牌桌)，這裡沿用同一組 `-p` 與所有 `-f`。全新部署略過這一步。

```sh
docker compose -p mahjong16-gateway -f deploy/gateway/compose.yaml -f deploy/gateway/funnel.yaml run --rm --no-deps -v "/absolute/path/to/hands-backup.sqlite3:/backup/hands.sqlite3:ro" web python -m app.replay backup /var/lib/mahjong16/hands.sqlite3 --db /backup/hands.sqlite3
docker compose -p mahjong16-gateway -f deploy/gateway/compose.yaml -f deploy/gateway/funnel.yaml run --rm --no-deps web python -m app.replay list --db /var/lib/mahjong16/hands.sqlite3
```

確認牌局列表後啟動：

```sh
docker compose -p mahjong16-gateway -f deploy/gateway/compose.yaml -f deploy/gateway/funnel.yaml up -d --no-build
```

在本機讀取 `login.txt`，私下交付帳密。初始化會建立私有設定並拒絕覆寫。
`funnel.yaml` 只在
loopback 開放 HTTP，外部 TLS 由 Funnel 提供。帳號輸錯三次會短暫封鎖帳號，封鎖
以帳號計算。Authelia 重啟後現有 session 會失效。
[Authelia 帳號封鎖](https://www.authelia.com/configuration/security/regulation/)

同一牌譜卷只能由一個 `web` 寫入，勿執行 `down -v`。確認本機 HTTP 入口後，再開放對外連線：

```sh
tailscale funnel --bg --https=443 http://127.0.0.1:8003
```

在瀏覽器驗證登入、重連和多人開房，再交付使用。

對局能否續接取決於引擎版本和牌譜格式。詳見 [網頁續局與重播](hand-recording.md#網頁續局與重播)。
