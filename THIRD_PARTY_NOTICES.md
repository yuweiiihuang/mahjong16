# 第三方授權聲明

mahjong16 自己的程式與文件採 [MIT](LICENSE)。下列第三方元件和內容不適用 MIT，依各自的授權使用。

| 元件 | 位置 | 版本 | 授權 | 授權全文 |
| --- | --- | --- | --- | --- |
| three.js | `ui/web/vendor/three.module.js`、`ui/web/vendor/three.core.min.js` | r180 | MIT | [`THREE-LICENSE.txt`](ui/web/vendor/THREE-LICENSE.txt) |
| three.js addons：`RoundedBoxGeometry` | `ui/web/vendor/RoundedBoxGeometry.js` | 隨 three.js（檔案未標版本） | MIT（three.js authors） | [`THREE-LICENSE.txt`](ui/web/vendor/THREE-LICENSE.txt) |
| SortableJS | `ui/web/vendor/sortable.core.esm.js` | 1.15.7 | MIT | [`SORTABLE-LICENSE.txt`](ui/web/vendor/SORTABLE-LICENSE.txt) |
| I.Mahjong-TW / JP 牌面字型（內木一郎） | `ui/web/assets/tiles/*.svg`、`ui/web/assets/tiles/fonts/mahjong-tw/`、`ui/web/assets/tiles/fonts/mahjong-jp/` | — | M+ 字型授權 | [`I-MAHJONG-LICENSE.txt`](ui/web/assets/tiles/fonts/I-MAHJONG-LICENSE.txt) |
| MeowCaTS 1.0 | `bots/native/meowcats/`（Docker `advanced` target 建置時取得上游原始碼） | 上游 commit `1e6ae5320d5e0d3d3b5d017ff83e05d02b9ba162` | LGPL-2.1 | [`LICENSE`](bots/native/meowcats/LICENSE) |
| 維基教科書〈臺灣麻將〉 | `docs/台灣麻將台數計算表.md`、`docs/rules/` 的章節結構 | 見各文件標示的固定版本 | CC BY-SA 4.0 | [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) |

## 牌面字型

牌面 SVG 取自 [I.Mahjong](https://github.com/SyaoranHinata/I.Mahjong) 的向量輪廓，移除了字型自帶的牌框並改了配色。
`ui/web/assets/tiles/*.svg`（筒、條、字牌、花牌）用 I.Mahjong-TW，`fonts/` 底下是可切換的萬字與日式牌面。
修改內容見[牌面 SVG 來源](ui/web/assets/tiles/fonts/README.md)。

## MeowCaTS

[MeowCaTS 1.0](https://github.com/fight5566jay/MeowCaTS_1.0) 是選用的電腦玩家，只在 Docker `advanced` target 中建置。
本 repo 只放橋接程式 `bridge.cpp`、相容性修補 `compatibility.patch` 和來源清單 `sources.json`；
上游原始碼在建置時固定到上面的 commit 取得。修補檔是對 LGPL 程式碼的修改，依 LGPL-2.1 提供。
`bridge.cpp` 與上游程式編成同一個執行檔，牌桌以子行程呼叫它，不連結 Python 程式。

`advanced` 映像在 `/opt/meowcats/` 附上：

- `LICENSE`：LGPL-2.1 全文。
- `source.tar.gz`：建置腳本、橋接程式、修補後的上游原始碼和編譯命令，可用來重新建置執行檔。

標準映像和原始碼 checkout 不含 MeowCaTS 上游程式碼。

## 維基教科書內容

[台數計算表](docs/台灣麻將台數計算表.md#外部玩法參考與署名)參考維基教科書〈臺灣麻將〉，署名、固定版本和修訂歷史連結寫在該文件。
[場規規格](docs/rules/README.md)只照它的章節排列，規則內容用自己的話改寫。
任何直接引用或改編自維基教科書的段落依 CC BY-SA 4.0 提供，不適用 MIT。
