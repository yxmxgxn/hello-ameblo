# hello-ameblo 引き継ぎメモ(2026-12-04 時点)

ハロプロ メンバーのアメブロを全文検索するサイト。https://ameblo.karin-archive.com
リポジトリ `yxmxgxn/hello-ameblo`(public のままにする方針)。API仕様は `ameblo-api-spec.md`。

## 構成
- `src/worker.js`: Cloudflare Worker。公開API・ページ(`/?m=`)・sitemap・クローラ用API・Cron(`7 * * * *` で GitHub Actions Crawl を dispatch、毎日JST20時台に dailyReport を Discord へ)。
- `public/`: 静的(`index.html` `app.js` `style.css` `about.html` `tech.html` `links.html`(手書き) `changes.html`)。`run_worker_first: true`。
- `schema.sql`: D1。`wrangler d1 execute hello-ameblo --remote --file schema.sql`。
- `crawler/crawl.py`(Python, Actions で実行), `crawler/fixes.tsv`(例外指定), `crawler/exclude.txt`。
- `.github/workflows`: `crawl.yml`(workflow_dispatch のみ。inputs: minutes / blogs / delete_ids), `deploy.yml`, `import.yml`。
- Cloudflare: D1 `hello-ameblo`、RL(120/分)、Secrets に `CRAWL_TOKEN` `TAKEDOWN_SALT`(**未設定なら要確認**。フォールバックのsaltは公開されている)、Discord Webhook。

## D1 スキーマ要点
`members(member_no,name,kana)` / `targets(blog,theme_id,member_no)`(SNSスプシ由来、毎回作り直し) / `blogs`(進捗: newest_id, cursor_page, done, ingested, total) / `entries`(entry_id PK, blog, theme_id/name, member_no, title, published, body, edited, ins/upd_datetime, publish_flg, restricted, gone_since) / `entry_fts`(FTS5 contentless, rowid=entry_id, bigram) / `checks`(削除チェック進捗) / `member_meta(groups, active)` / `groups` / `member_blogs`。
索引: `entries_member_pub(member_no,published)`, `entries_blog_pub`, `entries_pub`, `entries_blog_id`, `entries_member`, `entries_blog_theme`, 確認待ち(gone_since)の部分索引。

## クローラ運用
- 新着: ブログごとに `newest_id` より新しいものだけ。過去遡り: `cursor_page`、最古まで行けば `done=1`。
- 変更検知: `edited`(last_edit_datetime)。削除: 一覧に無い記事に `gone_since` 印→猶予後の再確認でも無ければ…**自動では消さない**。Discord通知のみ。人が確認して Crawl 手動実行の `delete_ids`(ID または `all`)で削除。毎日レポートに確認待ちを一覧表示。
- 手動で入れる記事は `entry-<数字>` の数字(記事ID)。
- 例外: `fixes.tsv` の `entry <id> <member_no>` / `theme` / `only`(誤分類の訂正。D1を直接触らずこちらへ)。
- 誰にも紐づかないテーマ・テーマなしは NULL のまま入り、通知対象。
- Actions は public リポジトリなら無料。private なら月 ~2,000分を超える。軽いD1操作・通知は Worker、長時間・大量リクエストは Actions に置く。

## 決定事項
- 1ページ30件。語ありは記事ID順で読み、1人/1ブログのときだけ公開日時索引で厳密順。about/tech には「ずれ」を簡潔に記載済(tech ~2,700字、about ~3,900字、リポジトリ/Git の話は載せない)。
- 件数は グループ横に出さず、メンバー名の後ろ `名前 (件数)`。ブログ絞りの「閉じる」、検索結果のメンバー名クリックで「◯◯のブログだけ見る」ポップアップ。
- カレンダー « » は前後の月の外側に最古/最新の投稿月へジャンプ(insta と同じ)。placeholder は「空白で新着 スペースと-で区切る 例: 音楽 -CD」。
- WebSub は断念・削除済み。favicon の不要ファイルは削除済み。
- `/links` はブログURL・テーマのポータル(手書きHTML)。フッターから。

## ID・順序の事実(詳細は `ameblo-id-timeline.md`)
- 記事IDはAmeba全体の連続カウンタ(Snowflakeではない)。現在 約4,300/時間。書き始め(下書き)で付くので予約投稿は公開日時と ±1日ずれる。2007–2009 は単調でない。
- 全ブログ共通なので、ID≒時刻の目盛りとして使え、ハロプロ以外も含むアメブロ全体の時系列推定に使える。
- 古い記事を後から取り込んでも、索引は行単位で更新されるだけで作り直しにはならない。

## noindex(3サイト共通方針)
アメブロ形: robots.txt に `Disallow: /api/`(`Allow: /api/members`)と `/_takedown`、Sitemap。`/api/*` は `X-Robots-Tag: noindex, nofollow`。/_takedown は meta+ヘッダ noindex。通常ページは index 可。insta/tiktok への揃え方は `robots-align.md`(別チャット作業)。

## 未了・候補
- insta/tiktok の robots/noindex 揃え(各リポジトリで)。`hello-insta` `hello-tiktok`(private)は未変更。
- `TAKEDOWN_SALT` の設定確認、Wiki/Issues 無効化の検討。
- mm-12ki「お知らせ」記事の扱い(古い宿題)。
- 毎日レポートに「テーマ未割当・新テーマ」の追加(提案済み、未依頼)。
- 3サイト統合タイムライン: ID/時刻の形は api-spec の比較表参照。
- ブランチ `claude/new-session-weonc9`(別チャットの analysis/)は残す。メモ類は `ccr-4303b200-1ji79d` に置いており main には無い。
