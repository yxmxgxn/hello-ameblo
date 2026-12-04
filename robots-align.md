# 検索エンジンへの見せ方を、アメブロ検索の形にそろえる(インスタ検索・TikTok検索)

別のチャットに貼って、そのサイトのリポジトリで、直してもらうための指示です。
基準は、アメブロ検索（https://ameblo.karin-archive.com）の形です。

## 1. 基準(アメブロ検索の形)

### 1-1. `robots.txt`
```
# 検索結果や投稿の抜粋は、検索エンジンに載せない。
# 画面の中身は /api/ から JS で読み込んでいるので、ここを読めなければ抜粋は描かれない。
# トップ・このサイトについて・仕組み のページ自体は載ってよい。
User-agent: *
Disallow: /api/
Disallow: /_takedown

Sitemap: https://<このサイトのドメイン>/sitemap.xml
```
- アメブロ検索は、このほかに `Allow: /api/members` を持つ。メンバー選択の一覧（`/?m=番号` へのリンク）を、検索エンジンにも描かせるため。**そのサイトに、同じ事情がなければ、要らない。**
- `/_takedown`（管理ページ）が無いサイトは、その行は省く。
- Cloudflare が自動で付ける「Content Signals」のコメントがあるときは、その下に、上のルールを足す（コメントだけで、ルールが空の状態をなくす）。

### 1-2. `/api/` 以下の応答ヘッダー
```
X-Robots-Tag: noindex, nofollow
```
- 検索、カレンダー、日ごと、メンバー・アカウントの一覧など、`/api/` 以下の**全部の応答**に付ける（エラーの応答も）。
- アメブロ検索では、Worker の JSON を返す関数の中で付けている（`src/worker.js` の `headers`）。

### 1-3. 管理ページ(`/_takedown` など)
- `<meta name="robots" content="noindex,nofollow">` と、`X-Robots-Tag: noindex, nofollow` の両方。`robots.txt` でも禁止する。
- トークンが合わないときは、404（存在自体を隠す）。

### 1-4. 公開ページ(トップ・このサイトについて・仕組み・日付 など)
- `<meta name="robots">` は付けない（載ってよい）。`X-Robots-Tag` も付けない。
- `<link rel="canonical">` は付ける。

### 1-5. サイトマップ
- `/sitemap.xml` を出す。公開ページの URL を入れる。`robots.txt` から参照する。

## 2. いまの状態と、直すところ(2026-12-04に確認)

| | アメブロ(基準) | インスタ検索(insta.karin-archive.com) | TikTok検索(tiktok.karin-archive.com) |
|---|---|---|---|
| `robots.txt` | `/api/`・`/_takedown` を禁止、サイトマップあり | **`Allow: /` のみ**。サイトマップあり | **ルールなし(Cloudflare のコメントだけ)**。サイトマップなし |
| `/api/` の `X-Robots-Tag` | `noindex, nofollow` | `noindex`(**nofollow なし**) | `noindex`(**nofollow なし**) |
| ページの `<meta name="robots">` | なし | なし | なし |
| サイトマップ | あり | あり | **なし(`/sitemap.xml` が 404)** |

### インスタ検索で直すこと
1. `robots.txt` に、`Disallow: /api/` を足す（`Allow: /` は、残してよい）。管理ページがあれば `Disallow: /_takedown` も。
2. `/api/` の応答の `X-Robots-Tag` を、`noindex` から `noindex, nofollow` に変える。

### TikTok検索で直すこと
1. `robots.txt` に、`User-agent: *`、`Disallow: /api/`、`Sitemap: https://tiktok.karin-archive.com/sitemap.xml` を足す（Cloudflare のコメントは、残してよい）。管理ページがあれば `Disallow: /_takedown` も。
2. `/api/` の応答の `X-Robots-Tag` を、`noindex` から `noindex, nofollow` に変える。
3. `/sitemap.xml` を作る（公開ページの URL を入れる。アカウントごとのページがあれば、それも）。

## 3. 直したあとの確かめ方
次のコマンドで、3サイトを同じように確認できる（`<host>` を入れ替える）。
```bash
H=https://<host>
curl -s $H/robots.txt
curl -s -D - -o /dev/null $H/api/accounts | grep -i x-robots-tag      # アメブロは /api/members などに読み替える
curl -s -o /dev/null -w "%{http_code}\n" $H/sitemap.xml                 # 200 になること
curl -s $H/ | grep -io '<meta name="robots"[^>]*>'                      # 何も出ないこと(公開ページは noindex なし)
```
期待する結果:
- `robots.txt` に `Disallow: /api/` と `Sitemap:` がある。
- `/api/` 以下の応答に、`x-robots-tag: noindex, nofollow` がある。
- `/sitemap.xml` が 200。
- トップなどの公開ページに、`<meta name="robots">` が無い。

## 4. 注意
- `Disallow: /api/` にすると、検索エンジンが、`/api/` の `noindex` を読めなくなる（読めない、が目的。抜粋は、JS で `/api/` から読み込むので、読めなければ、検索エンジンには、抜粋が出ない）。
- ページ自体は、載ってよい。載せたくないページがあれば、そのページの `<head>` に `<meta name="robots" content="noindex">` を足す。
- 変えたあとの反映は、Google 側で、数日〜数週間かかる。Search Console で、「ページ」の画面を見て確かめる。
