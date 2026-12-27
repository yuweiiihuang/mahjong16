# 用 Docker Compose 自架 mahjong16

先準備 Docker Engine 和 Docker Compose。使用 Docker Desktop 的話，切到 Linux 容器模式。
可以下載已發布的映像，也可以自己建置。牌譜存在資料卷裡。

## 安裝與啟動

到[發布頁](https://github.com/yuweiiihuang/mahjong16/releases)選一個版本，下載同版本的設定檔。
以下以 `v0.4.0` 為例。

```sh
git clone --branch v0.4.0 https://github.com/yuweiiihuang/mahjong16.git
cd mahjong16
```

在專案目錄外建立一個只有授權使用者可讀的通行碼檔，寫入一行至少 16 字元的通行碼。
接著在 `compose.yaml` 旁建立 `.env`，填入通行碼檔的絕對路徑。通行碼本身留在檔案裡。

```dotenv
MAHJONG_PASSWORD_FILE="/absolute/path/to/access-password.txt"
MAHJONG_PORT=8000
MAHJONG_IMAGE=ghcr.io/yuweiiihuang/mahjong16:v0.4.0
```

`MAHJONG_PORT` 設定主機埠，預設是 8000。`MAHJONG_IMAGE` 指定映像版本，不會自動更新。
映像包含標準與[進階](advanced-ai.md)電腦對手，不需另外設定。

在原生 Linux 上使用一般的 rootful Docker 時，容器以 UID 10001 讀取通行碼檔。
把檔案所有者設為 10001，權限設為 `0600`：

```sh
sudo chown 10001 /absolute/path/to/access-password.txt
sudo chmod 600 /absolute/path/to/access-password.txt
```

若用 rootless Docker 或啟用了 UID 映射，按映射後的主機 UID 設定讀取權限。

```sh
docker compose pull web
docker compose up -d --no-build --pull never --wait web
```

在 Docker 主機開啟 [http://localhost:8000](http://localhost:8000) 並輸入通行碼。改過主機埠的話，
把網址裡的 8000 換掉。用 `docker compose ps` 看容器狀態，啟動失敗時用
`docker compose logs --tail 100 web` 查原因。

### 自己建置映像

改過程式或想用尚未發布的內容時，把 `MAHJONG_IMAGE` 設成自訂的本機標籤，例如 `mahjong16:local`，
再從原始碼建置。通行碼檔和其他設定不變。

```sh
docker compose build web
docker compose up -d --no-build --pull never --wait web
```

### 猜錯與更換通行碼

連續猜錯 5 次後，要等 30 秒才能再試，這段時間輸入正確的通行碼也會被擋下。次數由全站共用，
因為反向代理後面分不出是誰在猜。已登入的人不受影響。

更換通行碼時，改好檔案再重建容器。舊通行碼的登入會立即失效，大家要用新通行碼重新登入。

```sh
docker compose up -d --no-build --pull never --force-recreate --wait web
```

## 分享牌桌

Compose 預設只把牌桌開在 Docker 主機的 `127.0.0.1`。要讓朋友從其他裝置連線，在主機上用 HTTPS
反向代理或隧道轉發到這個埠，並保留存取驗證。反向代理的設定要求見
[多人連線](multiplayer.md#部署與驗收)。需要讓朋友分別登入自己的帳號時，可加上
[Pocket ID／Passkey](pocket-id.md)。

## 更新與回復版本

先看新版的[變更紀錄](../CHANGELOG.md)，確認規則有沒有變、舊局能不能續打、能不能退回。
換版前先備份，記下目前的版本，等玩家打完再更新。接著切到新版的設定檔，把 `.env` 的 `MAHJONG_IMAGE`
改成同一版，再下載並啟動。以下以更新到 `v0.4.0` 為例，請換成要安裝的版本。

```sh
git fetch --tags
git checkout v0.4.0
docker compose pull web
docker compose up -d --no-build --pull never --wait web
```

變更紀錄寫明可以退回時，切回上一版的標籤，把 `MAHJONG_IMAGE` 也改回去，再執行同樣的啟動命令。
自己建置的映像也一樣，每版用不同的標籤，把 `pull` 換成 `build`。

換容器時，Compose project 名稱相同就會接回原本的 `hand-records` 資料卷。
`docker compose down` 會保留資料卷。加上 `-v` 就會一起刪除。
對局能否接續取決於規則版本，見 [網頁續局與重播](hand-recording.md#網頁續局與重播)。

## 備份與還原

容器把牌譜寫到 `/var/lib/mahjong16/hands.sqlite3`，牌桌開著也能做一致性備份。
備份前，先確認容器內和主機上的備份檔名都還沒用過。

下列命令以基本 Compose 部署為例。若使用 Pocket ID 或 Authelia，先確認現行 `web` 容器
掛載的是要備份的牌譜卷，再讓兩條命令沿用該部署的 Compose project、設定檔和環境設定
（依實際部署帶上 `-p`、所有 `-f` 及 `--env-file` 或環境變數）。

```sh
docker compose exec web python -m app.replay backup /var/lib/mahjong16/hands-backup.sqlite3 --db /var/lib/mahjong16/hands.sqlite3
docker compose cp web:/var/lib/mahjong16/hands-backup.sqlite3 ./hands-backup.sqlite3
```

備份裡有暗牌和牌牆。把檔案存到資料卷之外，只讓有權限的人讀取。
複製完成後，刪掉留在資料卷裡的那一份，下次才能用同樣的檔名備份。

```sh
docker compose exec web rm /var/lib/mahjong16/hands-backup.sqlite3
```

### 讓容器讀得到備份檔

還原時，容器以 UID 10001 讀取備份檔。原生 Linux 上，複製出來的檔案只有你自己能讀，
要先把群組改成 10001 並給群組讀取權限。其他人仍然讀不到。

```sh
sudo chgrp 10001 ./hands-backup.sqlite3
chmod 640 ./hands-backup.sqlite3
```

若用 rootless Docker 或啟用了 UID 映射，改用映射後的主機 GID。Docker Desktop 不需要這一步。

### 只驗證備份

這樣做可以確認備份還原得回來，原本的牌桌照常使用。還原到新的 Compose project，資料會寫進另一個資料卷。
這裡用 `mahjong16-recovery`，命令裡的主機路徑要換成備份檔的絕對路徑。

```sh
docker compose -p mahjong16-recovery run --rm --no-deps -v "/absolute/path/to/hands-backup.sqlite3:/backup/hands.sqlite3:ro" web python -m app.replay backup /var/lib/mahjong16/hands.sqlite3 --db /backup/hands.sqlite3
docker compose -p mahjong16-recovery run --rm --no-deps web python -m app.replay list --db /var/lib/mahjong16/hands.sqlite3
```

若目標資料庫已存在，備份命令會拒絕覆寫。第二條命令列出的牌局和原本相同，資料就還原好了。

想再確認網頁能開，就把 `.env` 的 `MAHJONG_PORT` 暫時改成沒用過的埠，啟動還原的牌桌，再把 `MAHJONG_PORT` 改回來。

```sh
docker compose -p mahjong16-recovery up -d --no-build --pull never --wait web
```

**用無痕視窗開啟還原的牌桌。** 瀏覽器的登入和玩家身分按主機名稱保存，不分埠號。用平常的視窗打開
同一個主機名稱的另一張牌桌時，備份之後才加入的玩家會被換成新身分，回到原本的牌桌就找不到自己的座位和紀錄。
無痕視窗會被當成新玩家，看不到別人的牌局紀錄是正常的，牌局以上面的列表為準。

驗證完，刪掉還原用的容器和資料卷。`-v` 會刪除資料，執行前確認命令裡是 `-p mahjong16-recovery`。

```sh
docker compose -p mahjong16-recovery down -v
```

### 正式改用還原的牌桌

備份之後打的牌不在備份裡，所以要先停掉原本的牌桌，再做最後一次備份。請玩家先打完手上的牌局。
原本的資料庫已經損壞時，跳過這一步，直接用最近一份驗證過的備份。

```sh
docker compose stop web
docker compose run --rm --no-deps web python -m app.replay backup /var/lib/mahjong16/hands-final.sqlite3 --db /var/lib/mahjong16/hands.sqlite3
docker compose cp web:/var/lib/mahjong16/hands-final.sqlite3 ./hands-final.sqlite3
```

設定好 `hands-final.sqlite3` 的讀取權限，還原到另一個新的 project，核對牌局列表後啟動。這裡用 `mahjong16-new`。
`MAHJONG_PORT` 維持原本的值。

```sh
docker compose -p mahjong16-new run --rm --no-deps -v "/absolute/path/to/hands-final.sqlite3:/backup/hands.sqlite3:ro" web python -m app.replay backup /var/lib/mahjong16/hands.sqlite3 --db /backup/hands.sqlite3
docker compose -p mahjong16-new run --rm --no-deps web python -m app.replay list --db /var/lib/mahjong16/hands.sqlite3
docker compose -p mahjong16-new up -d --no-build --pull never --wait web
```

網址和通行碼不變時，玩家用原本的瀏覽器就能找回座位和紀錄。網址的主機名稱變了，匿名玩家會變成新玩家。
使用 Pocket ID 時，帳號網址也要維持不變，見 [Pocket ID 的備份與還原](pocket-id.md#備份與還原)。

確認正常後，在 `.env` 加上 `COMPOSE_PROJECT_NAME=mahjong16-new`，之後的更新和備份命令才會用到新的牌桌。
原本的資料卷先留著。要退回時，拿掉這一行，用 `docker compose -p mahjong16-new stop web` 停掉新的牌桌，
再執行 `docker compose start web`。這段期間在新牌桌打的牌不會出現在原本的牌桌。

其他牌譜管理命令見 [牌譜指南](hand-recording.md)。
