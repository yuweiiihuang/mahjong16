# 發布版本

合併 PR 不會發布。維護者決定發布時才推送版本標籤，GitHub 再自動測試、建置映像並開發布頁。

## 版本號

版本號只在 `pyproject.toml` 維護。小修正加第三碼，例如 `v0.2.1`。有新功能、規則改變或舊局不能續打時
加第二碼，例如 `v0.3.0`。

## 步驟

1. 開一個 PR，執行 `uv version 0.2.0` 更新版本號與 `uv.lock`，再把 [變更紀錄](../CHANGELOG.md) 的
   「未發布」改成 `v0.2.0`，並回答規則、舊局續打和退回上一版三項。`domain/` 的 Python 檔或
   `engine/src/` 的 Rust 檔有任何改動，舊局就不能續打。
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

## 映像內容

每版發布一個標準映像，例如 `v0.2.0`，支援 amd64 與 arm64，包含標準與[進階](advanced-ai.md)電腦對手。
流程用 [`check_image.py`](../scripts/check_image.py) 核對 `/app` 的程式檔和 Git 追蹤的內容完全相同，
也確認映像沒有牌譜、通行碼或環境設定檔。Rust 引擎在建置階段編譯，映像只裝編譯好的套件，沒有 Rust 工具。帳號、金鑰、網址與牌譜都留在主機上，啟動時才掛載。
