# 參與開發

歡迎回報問題或送出修改。

## 回報問題

一般問題和建議請開 [Issue](https://github.com/yuweiiihuang/mahjong16/issues)，附上版本、操作步驟和看到的結果。
牌譜和備份有所有人的手牌，不要貼到公開的地方。

安全問題請到[私下回報頁面](https://github.com/yuweiiihuang/mahjong16/security/advisories/new)填寫，不要開公開的 Issue。

## 送出修改

改動較大，或會改變規則和操作方式時，請先開 Issue 討論。

1. 安裝 Python 3.13+、`uv` 和 Node.js 22，在專案目錄執行 `uv sync --locked`。需要的編譯工具見
   [直接用 Python 執行](README.md#直接用-python-執行)。
2. 修改程式並補上測試。規則和計分的依據見[場規規格](docs/rules/README.md)，程式結構見[文件索引](docs/README.md#程式結構)。
   結果會改變時，照[規則版本](docs/release.md#規則版本)換版本並更新固定牌局。
3. 執行測試。

   ```bash
   uv run --locked pytest -q
   node --test tests/web/*.mjs
   ```

   改到 `engine/` 的 Rust 程式時，推送前另外檢查格式和常見錯誤。第一次要先裝 [rustup](https://rustup.rs)，
   再安裝這個版本的工具：

   ```bash
   rustup toolchain install 1.96 --component clippy,rustfmt
   cd engine
   cargo +1.96 fmt --check
   cargo +1.96 clippy --locked -- -D warnings
   ```

   格式不符時執行 `cargo +1.96 fmt` 就會改好。

   改到 `solo/`、引擎或 `ui/web/` 時，另外照[單人靜態版的檢查](solo/README.md#checks)跑一次。

4. 送出 PR，照範本說明原本的問題、變更和驗證結果。畫面有變時附上截圖。

程式風格、檔案位置和 commit 格式見 [AGENTS.md](AGENTS.md)，人工撰寫和 AI 協作都適用。
送出的內容依本專案的 [MIT 授權](LICENSE)提供。
