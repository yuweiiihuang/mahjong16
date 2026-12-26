# 發布版本

合併 PR 不會發布。維護者決定發布時才推送版本標籤，GitHub 再自動測試、建置映像並開發布頁。

## 版本號

版本號只在 `pyproject.toml` 維護。小修正加第三碼，例如 `v0.2.1`。有新功能、規則改變或舊局不能續打時
加第二碼，例如 `v0.3.0`。

## 步驟

1. 開一個 PR，執行 `uv version 0.2.0` 更新版本號與 `uv.lock`，再把 [變更紀錄](../CHANGELOG.md) 的
   「未發布」改成 `v0.2.0`，並回答規則、舊局續打和退回上一版三項。[規則版本](#規則版本)和
   上一版相同，舊局就能續打。退回上一版時也一樣，兩版的規則版本相同，更新後開的局才能接著打。
   [README](../README.md) 和部署指南裡的下載命令也換成新版本。
2. 合併後，在 `main` 的該次提交建立並推送標籤。

   ```sh
   git tag v0.2.0
   git push origin v0.2.0
   ```

3. 等 [release 流程](../.github/workflows/release.yml) 完成，核對發布頁和映像。

標籤和版本號不同、變更紀錄缺項、提交不在 `main` 或任何測試失敗時，都不會發布。已發布的版本不能覆寫，
有問題就發下一版。

映像發布後就是公開的，不登入也能下載，也不能再改回私人。由 GitHub Actions 建立的套件會
[沿用儲存庫的可見度](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions#default-permissions-and-access-settings-for-packages-modified-through-workflows)，
不必另外設定。

## 規則版本

[`recording.py`](../domain/gameplay/recording.py) 的 `RULES_VERSION` 決定舊局能不能續打和重播。每局牌譜都記下
當時的版本，和目前相同才會重跑。下列任一項改變時加 1，並在同一個 PR 更新固定牌局。

- 行牌：發牌與補牌順序、能做的動作、叫牌優先順序、流局條件。
- 計分：台種成立條件、收付算法、預設台數。
- 預設場規，或場規設定的項目有增減。
- 牌譜保存的牌局狀態或每一步的內容。牌譜結構改到舊程式讀不懂時，另把同檔的 `FORMAT_VERSION` 加 1。

改註解、整理程式、加快速度、修改介面或電腦對手都不用換。自架者自訂場規或台數也不用換，每局都照開局時
保存的設定打完。

```sh
python scripts/fixed_hands.py update
```

`update` 會用新規則重跑 [`hands.json`](../tests/rules_version/hands.json) 裡的固定牌局並存下結果。
原本的動作變成不合法時，由標準電腦接手打完。更新後的牌局如果不再碰到原本要測的情況，測試會列出缺少的項目，
要補一局新的。

有兩個檢查防止漏換版本。測試重跑固定牌局，逐步比對牌局狀態、每家能做的動作和結算。CI 再和前一個提交
比較，固定牌局或[計台牌例](../tests/scoring/cases.json)的答案改了，版本卻沒有增加，就不會通過。

固定牌局涵蓋吃、碰、三種槓、聽牌、搶槓、多家同時叫牌、花胡、流局和每一種台，也包含主要場規開關。沒有涵蓋
每種手牌組合，也不檢查換莊和換圈。改動規則時要加上會受影響的牌局。

```sh
python -m app.replay record hand.json --seed 7
python scripts/fixed_hands.py add <名稱> <說明> hand.json
```

只能放電腦對局或自己排的牌，不要放真人牌譜。

## 映像內容

每版發布一個標準映像，例如 `v0.2.0`，支援 amd64 與 arm64，包含標準與[進階](advanced-ai.md)電腦對手。
流程用 [`check_image.py`](../scripts/check_image.py) 核對 `/app` 的程式檔和 Git 追蹤的內容完全相同，
也確認映像沒有牌譜、通行碼或環境設定檔。Rust 引擎在建置階段編譯，映像只裝編譯好的套件，沒有 Rust 工具。帳號、金鑰、網址與牌譜都留在主機上，啟動時才掛載。
