# アメブロ検索 API 仕様(統合タイムライン用メモ)

サイト: https://ameblo.karin-archive.com / 実装: `src/worker.js`(Cloudflare Worker + D1)
公開APIはすべて GET・認証なし・JSON。`/api/crawl/*` は Bearer 認証のクローラ専用(ここでは扱わない)。

## 共通
- 応答ヘッダ: `content-type: application/json`, `x-robots-tag: noindex, nofollow`, `cache-control: public, max-age=60`(ブラウザ向け)。
- キャッシュ: `cached()` が Cloudflare Cache API に **次の毎時20分まで**保存(クロール反映後に更新)。ヒット時 `x-cache: hit`。過ぎた日の `/api/day` は1時間。
- レート制限: `RL` バインディング、同一IP 120回/分(公開 /api/ のみ)。超過 429。
- 日時は JST の文字列。`published` は `2016-03-05T21:00:00.000+09:00`。API では `date` を `YYYY-MM-DD HH:MM` に整形。前方一致で年・月・日を引く。
- エラーは `{"error": "...", "results": [], "next": null}`(検索)。

## GET /api/search
| param | 意味 |
|---|---|
| `q` | 検索語。後述 |
| `m` | メンバー番号。`12` または `12,34`(カンマ区切り、最大300) |
| `b` | ブログID(例 `juicejuice-official`)。100字まで |
| `act=1` | 現役メンバーのみ(m・b が無いときだけ有効) |
| `d` | `2016` / `2016-03` / `2016-03-05`(published の前方一致)。あれば from/to より優先 |
| `from`,`to` | `2016` / `2016-03`。from は期間の初め、to はその年(月)の終わりまで |
| `order=old` | 古い順(既定は新しい順) |
| `cursor` | 続き。下記 |

応答:
```json
{"results":[{"id":"12985743368","url":"https://ameblo.jp/<blog>/entry-<id>.html",
 "title":"…","date":"2026-12-03 22:51","member_no":12,"member":"名前|null",
 "blog":"<blog>","blog_title":"短縮タイトル","theme":"テーマ名|null",
 "theme_url":"…/theme-<id>.html|null","blog_url":"https://ameblo.jp/<blog>/",
 "restricted":false,"snippets":["…前後40字…"]}],
 "next":"<cursor>|null","terms":["含む語(正規化後)"]}
```
- 本文全体は返さない。`snippets` は語の前後 `CTX=40` 字、最大 `MAX_SNIPPETS=2`。語なしのときは空。
- 1ページ = `PAGE=30` 件(SQL は31件読み、31件目があれば `next`)。
- `id` は文字列(桁が大きいため)。

### エラー (`error`)
`long`(>100字, `max`) / `many`(語>5, `max`) / `notonly`(除外語だけ) / `short`(かな1文字など短すぎ) / `empty`(記号・絵文字のみ) / `query`(D1例外, 500, `message`)。

### 検索語の扱い(`normalize` / `buildMatch`)
1. 正規化: NFKC → 小文字 → `[0-9a-z々〆ぁ-ヿ㐀-䶿一-鿿]` 以外を全部除去(長音「ー」は U+30FC でカタカナ範囲に含まれるため残る)。索引側も同じ関数(bigram化は Worker の取り込みAPI内)。
2. 空白(半角・全角)区切り、最大5語、重複除去。**全部 AND**。
3. 先頭 `-`/`－`/`‐`/`−` の語は除外(FTS5 `NOT`)。含む語が1つも無いと `notonly`。
4. 各語を bigram のフレーズにする(`"宮本 本佳 佳林"`)→連続一致=部分一致。
5. 1文字は漢字のみ可(`"字" *` 前方一致)。かな・英数1文字は無視され、全部消えれば `short`。
6. FTS5 は contentless(`entry_fts`, rowid = entry_id, title/body のbigram)。

### 並び順と cursor(重要)
| 条件 | 読み方 | 並び | cursor |
|---|---|---|---|
| 語あり・複数/全体 | FTS外側、`entry_fts.rowid`(=記事ID)順 | ページ内だけ published で並べ替え | 記事ID(整数) |
| 語あり・メンバー**1人** or ブログ1つ(m無) | `INDEXED BY entries_member_pub / entries_blog_pub`、`ORDER BY published, entry_id` | 厳密に公開日時順 | `published~entry_id` |
| 語あり・複数メンバー/現役のみ | メンバー絞り+FTS IN、記事ID順 | ページ内のみ published | 記事ID |
| 語なし・単独/全体 | `ORDER BY published, entry_id` | 公開日時順 | `published~entry_id` |
| 語なし・複数メンバー(2〜`MERGE_MAX`人 or 現役のみ) | 1人ずつ31件読んでマージ | 公開日時順 | `published~entry_id` |
- 記事IDは書き始めで付くので予約投稿は公開日時とずれる(±1日)。「語あり・全体」でページ境界をまたぐ入れ替わりが起こり得るのはこのため。`INDEXED BY` は ANALYZE で計画が変わるのを防ぐために必須。
- クライアントは `next` をそのまま `cursor` に渡すだけでよい(形式は不透明扱い)。

## GET /api/calendar?m=&b=&ym=&q=
- `m` 必須(無ければ `{"months":[],"days":[]}`)。複数可。`b` は m が1人のときだけ有効。
- `ym=YYYY-MM` を付けるとその月の日別も返す。`q` を付けると、その語を含む記事だけ数える(除外語のみなら無視)。
```json
{"months":[["2016-03",12],…],"days":[["2016-03-05",2],…]}
```
cache 300秒。

## GET /api/day?d=YYYY-MM-DD
その日の全ブログ全記事(`DAY_MAX` で打ち切り、`truncated`)。`published DESC`。
```json
{"d":"2026-12-03","results":[{"id","url","title","time":"HH:MM","member_no","member","blog","blog_title","blog_url","theme","theme_url"}],"truncated":false}
```
不正な d は 400 `{"error":"date"}`。今日分は300秒、過去日は3600秒。

## GET /api/members
```json
{"members":[{"no":12,"name":"…","kana":"…","active":1,"n":記事数,"groups":[1,2],"blogs":[{"id","title"}]}],
 "groups":[{"no","name"}],"blogs":[{"id","title"}],
 "stats":{"blogs","ingested","total","done","updated_at"}}
```
`n` は現在のブログ合算の記事数。`blogs`(トップ)は記事が1件でもあるブログ全部(ブログだけで絞る用)。

## ページ(HTML)
- `/` 検索。`/?m=<番号>` はメンバー個別ページ(サーバ側で title/description/canonical を差し込み。sitemap に162件)。`/about` `/tech` `/links` `/changes`。
- `/_takedown`: 削除依頼フォーム(noindex、IPハッシュ `TAKEDOWN_SALT`、レート制限)。
- `/robots.txt`: `Disallow: /api/`(`Allow: /api/members`)、`Disallow: /_takedown`、Sitemap。`/sitemap.xml` は 6ページ + `/?m=` 162件。

## insta / tiktok との形の比較(統合時の論点)
| | ameblo | insta | tiktok |
|---|---|---|---|
| 一覧 | `/api/search` | `/api/posts?limit=&account=…` | `/api/posts?limit=…` |
| 主キー | `id`(記事ID, 全Ameba共通カウンタ) | `id`(IGメディアID) | `id`(動画ID, Snowflake系で時刻内包) |
| 時刻 | `date`(JST分) | `ts`(JST分) | `ts`(JST分) |
| 人 | `member_no`+`member`(複数ブログを束ねる) | `account`(username)。`/api/accounts` に name/section | 同左(`account`,`name`,`section`) |
| 本文 | `snippets[]`(語周辺) | `excerpt` | `excerpt`(+`music_*`) |
| URL | `url` | `permalink` | `permalink` |
| 種別 | `theme` | `media_type` | `music_*` |
| ページ送り | `next`(cursor) | 要確認(`/api/posts` のパラメータ) | 同左 |
| カレンダー | `/api/calendar?m=…` | `/api/calendar` | `/api/calendar` |
- 時刻文字列は3サイトとも JST の `YYYY-MM-DD HH:MM` で揃えやすい。統合は `published` 前方一致 + `ts` で並べ、`source: ameblo|insta|tiktok` を足すのが素直。
- メンバー軸は ameblo だけ `member_no`(SNSスプシ accounts の1列目と同じ番号)。insta/tiktok は `account` なので、スプシ経由の対応表が要る。
- 語の扱い(bigram+AND+`-`除外・最大5語/100字)は ameblo のもの。insta/tiktok の `q` 仕様は各リポジトリの `src/worker.js` で確認すること。
