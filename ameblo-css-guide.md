# CSS 整理メモ(3サイト統合用)

対象: `public/style.css`(ameblo 381行)。insta は452行、tiktok は381行でほぼ同形。
3サイトは「寸法・部品の形は ameblo に揃え、色とフォントだけ違う」方針で作られている。統合するなら **共通CSS 1本 + サイト別テーマ(変数だけ)** に分けるのが素直。

## 0. 現状要らないものの整理(実施済み・style.css)
HTML・JS・Worker の出力と突き合わせて未使用のクラスを調べた結果、実際に使われていないのは次の2つだけ(`.l1〜.l4` は JS が `l${level}` で付けるので使用中)。
- 削除: `.hint`(どこからも使われていない)
- 削除: `.tag.part`(グループ選択UIをやめた名残)
- 整理: `.sec-h h3 { margin:0 !important }` を、`.panel-sec h3` の直後に置く通常の指定に(`!important` 廃止)
- 整理: 「about / tech ページ」と「about ページ」に分かれていたコメントを1つに統合
381行 → 377行。見た目は変わらない。insta/tiktok の style.css にも同じ名残があるか(`.hint` など)は未確認。

## 1. サイトごとに違うもの(テーマ層に切り出す候補)
| 変数/項目 | ameblo | insta | tiktok |
|---|---|---|---|
| `--bg` | `#fafaf8` | `#ffffff` | `#ffffff` |
| `--line` | `#e4e2dd` | `#e3e3e3` | `#e3e3e3` |
| `--accent` | `#2d8c3c`(アメブロの緑) | `#695245`(初代アイコンの茶) | `#161616` |
| `--beige` | なし | `#CCBFB3` | `#d9d9d9` |
| `--cell1..4` | 固定の緑4段 `#c6e5c9 #7bc583 #41ad4f #2d8c3c` | `--accent` から `color-mix` (22/48/74%/100%) | 同左 |
| `font-family` | `"Hiragino Sans", Meiryo, "Yu Gothic Medium", system-ui, …` | `-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial` | `"Proxima Nova", Arial, Tahoma, "PingFang SC"` |
共通: `--surface:#fff` `--text:#1f1f1f` `--muted:#6b6b6b` `--accent-ink:#fff` `--mark:#fff0a8` `--mark-ink:#1f1f1f` `--cell0:#f0f0ec`、`color-scheme: only light`(ダークモード無効)。
→ 統合時は ameblo の `--cell*` も `color-mix` 方式に寄せれば、**テーマ = `--accent` / `--bg` / `--line` / `--font` の4つ**で済む。タイムラインで混在表示するなら、ソースごとに `data-src="ameblo|insta|tiktok"` を付けて `--accent` を差し替える形が使える。

## 2. 共通部品(ameblo の style.css の構成と役割)
| ブロック | クラス | 備考 |
|---|---|---|
| 基本 | `body, main, .site-head, .site-foot` | 本文幅 760px、`main.wide` は 1040px。`scrollbar-gutter: stable` |
| 検索 | `.search .q-row input button .opts .hint` | 角丸 12/8px、ボタンは `--accent` ベタ |
| メンバー選択 | `.pick-open .chips .chip .panel .panel-h .ghost .gsearch .panel-sec .taglist .tag(.on/.part)` | ameblo の選択UI。insta/tiktok は同じ見た目を `.gb .ab .pk .picked .gaccs` で別実装(下記) |
| 日付 | `.cal .years .days .month-nav .dfield .dsel` | `.l1〜.l4` が件数の濃淡。`.cur` `.on` が選択状態。480px以下で「件」を省略 |
| 結果 | `.status .results li h2 .meta .snip mark .locked .more` | `.results:empty {min-height:70vh}` と `.results.loading {opacity:.45}` はレイアウト揺れ防止 |
| 名前→絞り込み | `.meta button.who`, `dialog.ask .ask-btns` | ameblo のみ(結果の名前から「◯◯のブログだけ見る」) |
| 文書ページ | `main.doc …`, `.doc-lead .note` | about/tech/links 共通。`strong` は accent 色、リンクは下線で控えめ |
| /day | `.daybar .daygrid .gnav .gitem` | 720px以下でグループが横スクロールのピルになる |
| 削除依頼 | `.td .hp` | `.hp` はハニーポット(画面外) |
| 補助 | `.bsel .bline .bclear`, `.site-foot .share`, `.links` | ameblo のブログ絞り・フッター共有・リンク集 |

## 3. insta/tiktok が ameblo と違う実装(統合で整理が要る所)
- メンバー選択: ameblo は `.tag/.chip/.panel-sec`、insta/tiktok は `.gb/.ab/.pk/.gaccs/.picked/.other/.gall`(「選ぶと太字でも幅が変わらない」用の `::after` 疑似要素つき)。アカウント単位(insta/tiktok)と member_no 単位(ameblo)の違いが原因。**タイムラインではメンバー軸に統一するなら ameblo 側 `.tag` 系に寄せる**。
- insta/tiktok だけ `input, select, button { font: inherit; color: var(--text); }` をグローバルに置く(ameblo は各ルールに個別記述)→ 共通化するなら全体指定の方が短い。
- insta は `.panel-r`(「その他」と「閉じる」同じ行)、`.hint` の margin 0 など細部が少し違う。`import.html` 用のスタイルも insta/tiktok にだけある。

## 4. 整理案(未実施)
1. `base.css`: reset・`body`・`.site-*`・ボタン/入力・`.search .opts .panel .chip .tag .cal .years .days .results .meta .snip .more .doc .td .links`(=上表の共通)。値は全部変数経由。
2. `theme-<site>.css`(または `[data-src]` セレクタ): 上の4変数 + 必要なら `--cell*`。
3. ameblo 固有を別ファイルへ: `.meta button.who/.ask`(名前ダイアログ)、`.bsel/.bline/.bclear`(ブログ絞り)。
4. 重複の削除候補: `main.doc` が2ブロックに分かれている(中身の統合は未実施)、`.status .ghost.inline` などの1行ルール。
5. ハードコード色の変数化: `.g-note { color:#b3261e }`(エラー赤)を `--danger` に。
6. メディアクエリは 420 / 480 / 560 / 720px が混在 → 480(スマホ)と 720(タブレット境)の2つに整理できそう。
7. タイムライン用の新規部品(ソース表示バッジ `.src`、混在カード)は `base.css` に追加し、`--accent` ではなくソース色変数で塗る。

## 5. 注意
- フォントは Web フォント不使用(端末標準)。統合サイトでソースごとに変えるなら `font-family` は `--font` 変数にする(ameblo のメイリオ/ヒラギノ並びは日本語向け)。
- `--cell*` は日付表(`.years/.days`)の濃淡で、淡→濃で文字色が `--accent-ink` に切り替わる(`.l3 .l4`)。accent が淡い色になる場合はここのコントラストを再確認。
- `color-scheme: only light` と `html{-webkit-text-size-adjust:100%}` は3サイト共通の前提。
