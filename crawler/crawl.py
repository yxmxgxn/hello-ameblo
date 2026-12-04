"""アメブロを巡回して記事本文を検索用D1に取り込むクローラ。

対象ブログとメンバーの対応は karin-archive の SNSスプシ(accounts)から読む:
  platform=ameblo   → ブログ丸ごとその人      (ID列=ブログID)
  platform=ameblo_g → グループブログのテーマ    (ID列=ブログID, MEMBER列=テーマ番号)

1回の実行でやること:
  1. スプシの対応表を Worker に送る(紐づけが変わった記事はWorker側で付け直す)
  2. 新着: 各ブログの entrylist を1ページ目から読み、取り込み済みの最新IDより新しい記事を取る
  3. 遡り: 過去記事が残っているブログを1ページ(20件)ずつ順番に遡る。予算(件数/時間)が尽きたら終了
     次回は続きから(進み具合は D1 の blogs テーブルに持つので、実行環境は状態を持たない)

アメブロのページには window.INIT_DATA に JSON が埋まっていて、
  entrylist(-N).html : 20件ずつの記事一覧(タイトル・日時・テーマ。本文は無い)
  entry-ID.html      : その記事の本文(entry_text, HTML)
が取れる。本文は記事ページを1件ずつ読むしかない。

使い方:
  python crawler/crawl.py --api https://<worker>/ --token $CRAWL_TOKEN
  python crawler/crawl.py --api http://localhost:8787 --token dev --blogs angerme-new --max-fetch 60
"""
from __future__ import annotations

import argparse
import csv
import io
import http.client
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
import urllib.error
import urllib.request
from html.parser import HTMLParser

ACCOUNTS_CSV = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vSLHCVWWxyVI5GS9SSohSNYL4U-uY4jekuMXbaKYXYjWrSZlgSxGV0BFvnCWRrd-A4Z5sqkoRwRyDqD/pub"
    "?gid=1522035537&single=true&output=csv"
)
# メンバーの「よみがな」だけはこちら(ハロプロメンバーのスプシ)から読む
MEMBERS_CSV = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vQFLNyFnLg0oxCm_39mnbRCwttmKUKffQk7_nAZxeydw41KBaFHTR9TqHsHvYvcsZ5Bgl1fQlBPCs0Q/pub"
    "?gid=837040930&single=true&output=csv"
)
UA = "Mozilla/5.0 (compatible; hello-ameblo-crawler/0.1; +https://ameblo.karin-archive.com/)"
PER_PAGE = 20
POST_BATCH = 20

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a)


# ============================ アメブロ ============================

# 削除チェック1ページ(一覧20件)で「見つからない」がこれを超えたら、削除ではなく異常とみなす
MAX_GONE_PER_PAGE = 5
DAILY_HOUR_JST = 4   # 1日1回の見回り(書いていないブログの新着・各ブログの新しい方)をする回


class Ameblo:
    def __init__(self, delay: float):
        self.delay = delay
        self.fetches = 0
        self._last = 0.0
        self.last_status = 0  # 直前のリクエストのHTTPステータス(通信エラーは0)
        self.why = ""  # entry_status の判定理由(ログ用)
        self.noindex: dict[str, bool] = {}  # ブログ → 一覧ページに noindex が付いていたか

    def get(self, url: str, tries: int = 3) -> str | None:
        for n in range(tries):
            wait = self._last + self.delay - time.time()
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            self.fetches += 1
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.last_status = r.status
                    return r.read().decode("utf-8", "replace")
            except urllib.error.HTTPError as e:
                self.last_status = e.code
                if e.code in (404, 410):
                    return None
                log("  ! HTTP", e.code, url)
            except Exception as e:  # noqa: BLE001 タイムアウト等は数回やり直す
                self.last_status = 0
                log("  !", type(e).__name__, url)
            time.sleep(5 * (n + 1))
        return None

    @staticmethod
    def init_data(page: str | None) -> dict | None:
        if not page:
            return None
        m = "window.INIT_DATA="
        i = page.find(m)
        if i < 0:
            return None
        i += len(m)
        j = page.find(";window.", i)
        try:
            return json.loads(page[i:j])
        except ValueError:
            return None

    def entry_list(self, blog: str, page: int):
        """(記事の一覧[新しい順], paging, ブログ名) を返す。取れなければ None。"""
        suf = "" if page == 1 else f"-{page}"
        html = self.get(f"https://ameblo.jp/{blog}/entrylist{suf}.html")
        # ブロガーが「検索エンジンに載せない」にしているか(<meta name="robots" content="…noindex…">)
        if html:
            self.noindex[blog] = any("noindex" in t.lower()
                                     for t in re.findall(r"<meta\s[^>]*>", html) if 'name="robots"' in t)
        d = self.init_data(html)
        if not d:
            return None
        es = d.get("entryState", {})
        emap = es.get("entryMap", {})
        paging, order = {}, []
        for v in es.get("blogPageMap", {}).values():
            paging = v.get("paging") or {}
            order = v.get("data") or []
        entries = [emap[str(i)] for i in order if str(i) in emap] or list(emap.values())
        entries.sort(key=lambda e: int(e["entry_id"]), reverse=True)
        title = ""
        for b in d.get("bloggerState", {}).get("blogMap", {}).values():
            title = b.get("blog_title") or title
        title = re.sub(r"\s*Powered by Ameba\s*$", "", title).strip()
        return entries, paging, title

    def entry_body(self, blog: str, entry_id) -> str | None:
        d = self.init_data(self.get(f"https://ameblo.jp/{blog}/entry-{entry_id}.html"))
        if not d:
            return None
        e = d.get("entryState", {}).get("entryMap", {}).get(str(entry_id)) or {}
        return e.get("entry_text") or ""

    def entry_status(self, blog: str, entry_id) -> str:
        """記事がまだ公開されているか。"alive" / "gone" / "unknown"(確かめられなかった)。
        消すのは "gone" と確定したときだけ。通信エラー等は "unknown" で次回に回す。"""
        page = self.get(f"https://ameblo.jp/{blog}/entry-{entry_id}.html")
        self.why = f"HTTP {self.last_status}"
        if page is None:
            return "gone" if self.last_status in (404, 410) else "unknown"
        d = self.init_data(page)
        e = (d or {}).get("entryState", {}).get("entryMap", {}).get(str(entry_id))
        if not e:
            self.why = "ページはあるが記事データが読めない"
            return "unknown"
        self.why = f"publish_flg={e.get('publish_flg')!r}"
        return "alive" if e.get("publish_flg") in (None, "open") else "gone"


# 本文として扱わない埋め込み。ページ上は見えていても本人の文章ではなく、検索のノイズになる
#   ogpCard_*      : URLを貼ると出るリンクカード(リンク先のタイトル・説明文)
#   twitter-tweet  : Xポストの埋め込み(公式の告知の引用など)
#   instagram-media: Instagramの埋め込み
SKIP_CLASSES = {"ogpCard_root", "ogpCard_wrap", "twitter-tweet", "instagram-media"}
SKIP_TAGS = {"script", "style", "noscript", "iframe", "svg"}
BLOCK_TAGS = {"br", "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "blockquote", "article"}
VOID_TAGS = {"br", "img", "hr", "input", "meta", "link", "wbr", "source", "embed", "col", "area", "param", "track"}


class _BodyText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0  # 除外中の要素の入れ子の深さ

    def handle_starttag(self, tag, attrs):
        if tag in VOID_TAGS:
            if not self.skip and tag == "br":
                self.out.append("\n")
            return
        if self.skip:
            self.skip += 1
            return
        cls = set((dict(attrs).get("class") or "").split())
        if tag in SKIP_TAGS or cls & SKIP_CLASSES:
            self.skip = 1
            return
        if tag in BLOCK_TAGS:
            self.out.append("\n")

    def handle_startendtag(self, tag, attrs):
        if not self.skip and tag == "br":
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in VOID_TAGS:
            return
        if self.skip:
            self.skip -= 1
            return
        if tag in BLOCK_TAGS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(s: str) -> str:
    p = _BodyText()
    p.feed(s or "")
    p.close()
    text = "".join(p.out).replace("\u00a0", " ")
    lines = [re.sub(r"[ \t\u3000]+", " ", ln).strip() for ln in text.split("\n")]
    out, blank = [], False
    for ln in lines:
        if ln:
            out.append(ln)
            blank = False
        elif not blank and out:
            out.append("")
            blank = True
    return "\n".join(out).strip()


# ============================ Worker API ============================

class Fixes:
    """crawler/fixes.tsv。対応表(スプシ)では決められない記事の扱いを書いたもの。"""

    def __init__(self, path: str):
        self.theme: dict[tuple[str, str], int | None] = {}
        self.entry: dict[str, int | None] = {}
        self.title: dict[str, list[tuple[str, int]]] = {}
        self.default: dict[str, int | None] = {}
        self.only: dict[str, set[str]] = {}   # ブログ → 取り込むテーマ(ここに無いテーマは取り込まない)
        if not os.path.exists(path):
            return
        for raw in open(path, encoding="utf-8"):
            line = raw.split("#")[0].strip()
            if not line:
                continue
            f = [x.strip() for x in line.split("\t") if x.strip()]
            if len(f) < 2:
                continue
            kind = f[0]
            if kind == "theme" and len(f) >= 3 and "/" in f[1]:
                blog, theme = f[1].split("/", 1)
                self.theme[(blog, theme)] = None if f[2] == "-" else int(f[2])
            elif kind == "entry" and len(f) >= 3:
                self.entry[f[1]] = None if f[2] == "-" else int(f[2])
            elif kind == "title" and len(f) >= 4 and "/" in f[1]:
                blog, theme = f[1].split("/", 1)
                self.title.setdefault((blog, theme), []).append((f[2].lower(), int(f[3])))
            elif kind == "only" and "/" in f[1]:
                blog, theme = f[1].split("/", 1)
                self.only.setdefault(blog, set()).add(theme)
            elif kind == "default" and "/" in f[1]:
                blog, theme = f[1].split("/", 1)
                self.default[(blog, theme)] = None if f[2] == "-" else int(f[2])

    def member(self, blog: str, entry: dict):
        """(指定あり?, メンバー番号) を返す。メンバー番号 None は「取り込まない/決めない」。"""
        eid = str(entry["entry_id"])
        if eid in self.entry:
            return True, self.entry[eid]
        key = (blog, str(entry.get("theme_id") or ""))
        if key in self.theme:
            return True, self.theme[key]
        rules = self.title.get(key)
        if rules:
            t = (entry.get("entry_title") or "").lower()
            best, at, ln = None, -1, 0
            for k, no in rules:      # 名前が複数あるときは後ろにある方(署名はふつう末尾)
                i = t.rfind(k)
                if i > at or (i == at and i >= 0 and len(k) > ln):
                    if i >= 0:
                        best, at, ln = no, i, len(k)
            if best is not None:
                return True, best
            if key in self.default:
                return True, self.default[key]
        return False, None

    def payload(self) -> dict:
        return {
            "themes": [{"blog": b, "theme_id": t, "member_no": n} for (b, t), n in self.theme.items()],
            "entries": [{"entry_id": e, "member_no": n} for e, n in self.entry.items()],
            "titles": [{"blog": b, "theme_id": t, "key": k, "member_no": n}
                       for (b, t), rs in self.title.items() for k, n in rs],
            "defaults": {f"{b}\t{t}": n for (b, t), n in self.default.items()},
            "only": [{"blog": b, "themes": sorted(ts)} for b, ts in self.only.items()],
        }


def times(e: dict) -> dict:
    """一覧・記事ページにある日時と公開状態。一覧を読むだけで取れるので、全部記録しておく。"""
    return {
        "edited": e.get("last_edit_datetime") or "",
        "ins_datetime": e.get("ins_datetime") or "",
        "upd_datetime": e.get("upd_datetime") or "",
        "publish_flg": e.get("publish_flg") or "",
    }


class DbLimit(Exception):
    """D1 の上限(無料枠の容量・1日の書き込み数)に当たった。"""


class Api:
    def __init__(self, base: str, token: str):
        self.base = base.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
        req = urllib.request.Request(
            self.base + path, data=data, method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                     "User-Agent": UA},
        )
        for n in range(4):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                msg = e.read().decode("utf-8", "replace")[:300]
                if e.code == 507:
                    raise DbLimit(msg) from None
                if e.code < 500:
                    raise RuntimeError(f"{method} {path} -> {e.code} {msg}") from None
                log("  ! api", e.code, path, msg)
            except urllib.error.URLError as e:
                log("  ! api", e.reason, path)
            except (http.client.HTTPException, ConnectionError, TimeoutError) as e:
                # 応答の前に接続を切られた(RemoteDisconnected)・時間切れ。一時的なものなのでやり直す。
                # Worker の API はどれも何度送っても同じ結果になる(INSERT OR REPLACE・取り込み済みの確認)
                log("  ! api", type(e).__name__, path)
            time.sleep(3 * (n + 1))
        raise RuntimeError(f"{method} {path} failed")


# ============================ 対象の読み込み ============================

# グループ番号 → 表示名(SNSスプシの縦持ち GroupNo/SubGroup の値。karin の generate_sns.py と同じ)
GROUPNO = {
    1: "平家みちよ", 2: "モーニング娘。", 3: "太陽とシスコムーン", 4: "ココナッツ娘。",
    5: "カントリー娘。", 6: "メロン記念日", 7: "Berryz工房", 8: "松浦亜弥", 9: "℃-ute",
    10: "真野恵里菜", 11: "アンジュルム", 12: "Juice=Juice", 13: "カントリー・ガールズ",
    15: "つばきファクトリー", 16: "BEYOOOOONDS",
    17: "OCHA NORMA", 18: "ロージークロニクル",
    # 14: こぶしファクトリー は選択肢に出さない(スプシにはあるが、ここに入れない)
    # 101〜: OG の見出し(インスタ検索の J.P ROOM・UP-FRONT CREATE・UP-FRONT PROMOTION と同じ)。スプシのグループ番号ではない
    101: "J.P ROOM", 102: "UP-FRONT CREATE", 103: "UP-FRONT PROMOTION",
}
# OG の見出しに入る人(スプシの名前で)。hello-insta の crawler/fetch.py の OG_ORDER と同じものを保つ(増減時は両方直す)。
# 現役グループの人は入れない(現役は現役のグループのまま)。UP-FRONT PROMOTION は所属(affiliation)が upfrontpromotion の人
OG_GROUPS = {
    101: ["譜久村聖", "竹内朱莉", "石田亜佑美", "佐藤優樹", "宮崎由加", "宮本佳林",
          "植村あかり", "佐々木莉佳子", "稲場愛香", "森戸知沙希", "小関舞", "浅倉樹々",
          "島倉りか"],   # 所属が J.P ROOM になった(インスタ検索と同じ)
    102: ["安倍なつみ", "飯田圭織", "石川梨華", "勝田里奈", "熊井友理奈", "里田まい", "鈴木愛理",
          "須藤茉麻", "高橋愛", "田中れいな", "中澤裕子", "中島早貴", "牧野真莉愛", "真野恵里菜",
          "矢口真里", "矢島舞美", "保田圭", "山岸理子", "飯窪春菜", "辻希美", "藤本美貴"],
}
UPFRONT_PROMOTION_AFF = "upfrontpromotion"
# 現役グループ(affiliation の値)。これ以外(jproom/free/retirement等)は現役ではない
ACTIVE_AFFILIATIONS = {
    "morningmusume", "angerme", "juicejuice", "tsubakifactory",
    "beyooooonds", "ochanorma", "rosychronicle",
}


def _read_csv(src: str) -> str:
    if not re.match(r"https?://", src):
        with open(src, encoding="utf-8-sig") as f:
            return f.read()
    for n in range(4):   # Google 側が一時的に落ちることがあるので数回やり直す
        try:
            with urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": UA}), timeout=60) as r:
                return r.read().decode("utf-8-sig")
        except Exception as e:  # noqa: BLE001
            log("  ! スプシ取得失敗", type(e).__name__, e)
            time.sleep(5 * (n + 1))
    raise RuntimeError("対応表(スプシ)が取得できなかった")


def load_kana(src: str) -> dict[int, str]:
    """メンバー番号 → よみがな。取れなければ空(あいうえお順が使えなくなるだけ)。"""
    try:
        rows = list(csv.reader(io.StringIO(_read_csv(src))))
    except Exception as e:  # noqa: BLE001
        log("  ! よみがなが取れなかった", type(e).__name__, e)
        return {}
    if not rows:
        return {}
    head = rows[0]
    col = next((i for i, c in enumerate(head) if "よみ" in c or "ヨミ" in c or c.lower() in ("yomigana", "kana")), None)
    if col is None:
        return {}
    out = {}
    for r in rows[1:]:
        if len(r) > col and r[0].strip().isdigit() and r[col].strip():
            out[int(r[0])] = r[col].strip()
    return out


def load_targets(src: str):
    """(メンバー, グループ, ブログ/テーマの紐づけ) を返す。"""
    rows = list(csv.reader(io.StringIO(_read_csv(src))))[1:]
    names, targets = {}, {}
    groups: dict[int, list[int]] = {}   # メンバー番号 → グループ番号
    active: set[int] = set()
    promo: set[int] = set()             # 所属が UP-FRONT PROMOTION の人

    for r in rows:
        r = (r + [""] * 5)[:5]
        no, name, platform, bid, theme = (x.strip() for x in r)
        if not no.isdigit():
            continue
        num = int(no)

        if platform == "affiliation":
            if bid in ACTIVE_AFFILIATIONS:
                active.add(num)
            if bid == UPFRONT_PROMOTION_AFF:
                promo.add(num)
            continue
        if platform in ("GroupNo", "SubGroup"):
            if bid.isdigit() and int(bid) in GROUPNO and int(bid) not in groups.get(num, []):
                groups.setdefault(num, []).append(int(bid))
            continue
        if platform not in ("ameblo", "ameblo_g") or not bid:
            continue

        # ID列に theme-xxx.html 付きで入っている場合も拾う
        m = re.match(r"(?:https?://ameblo\.jp/)?([\w-]+)(?:/theme-(\d+)\.html)?", bid)
        if not m:
            continue
        blog = m.group(1)
        theme = theme if platform == "ameblo_g" else ""
        theme = theme or (m.group(2) or "")
        if platform == "ameblo_g" and not theme:
            continue  # テーマ不明のグループブログ行は誰の記事か決められないので紐づけない
        names[num] = name
        targets[(blog, theme)] = num

    # OG の見出し(現役の人は入れない)
    og_of = {re.sub(r"\s", "", n): g for g, ns in OG_GROUPS.items() for n in ns}
    for k, v in names.items():
        if k in active:
            continue
        g = og_of.get(re.sub(r"\s", "", v)) or (103 if k in promo else None)
        if g and g not in groups.setdefault(k, []):
            groups[k].append(g)
    members = [{
        "member_no": k,
        "name": v,
        # LIKE で引くので前後にもカンマを付けた ",11,12," の形にする
        "groups": ("," + ",".join(str(g) for g in groups.get(k, [])) + ",") if groups.get(k) else "",
        "active": 1 if k in active else 0,
    } for k, v in sorted(names.items())]
    used = {g for k in names for g in groups.get(k, [])}
    return (
        members,
        [{"group_no": g, "name": GROUPNO[g]} for g in sorted(used)],
        [{"blog": b, "theme_id": t, "member_no": n} for (b, t), n in sorted(targets.items())],
    )


EXCLUDE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exclude.txt")


def load_exclude() -> set[str]:
    """exclude.txt のブログIDは巡回しない(取り込み済みの分も削除する)。# 以降はコメント。"""
    if not os.path.exists(EXCLUDE_FILE):
        return set()
    with open(EXCLUDE_FILE, encoding="utf-8") as f:
        return {ln.split("#", 1)[0].strip() for ln in f} - {""}


# ============================ 巡回 ============================

class Crawler:
    def __init__(self, api: Api, ab: Ameblo, max_fetch: int, deadline: float, fixes: "Fixes"):
        self.api = api
        self.ab = ab
        self.fixes = fixes
        self.max_fetch = max_fetch
        self.deadline = deadline
        self.inserted = 0
        self.deleted = 0
        self.suspect = 0  # 今回初めて「消えたかも」と印を付けた記事数
        self.edited = 0
        self.skip: set[str] = set()   # 今回の実行で取り込まないと分かったブログ(noindex)

    def budget_left(self) -> bool:
        return self.ab.fetches < self.max_fetch and time.time() < self.deadline

    def drop(self, blog: str, e: dict) -> bool:
        """例外指定で「取り込まない」とされている記事か。
        記事単位・テーマ単位で "-" と書かれたものだけ。タイトルで決まらなかった記事は
        (書き手を空欄にして)取り込む。"""
        eid = str(e["entry_id"])
        if eid in self.fixes.entry:
            return self.fixes.entry[eid] is None
        keep = self.fixes.only.get(blog)
        if keep is not None and str(e.get("theme_id") or "") not in keep:
            return True
        return self.fixes.theme.get((blog, str(e.get("theme_id") or "")), 0) is None

    def fetch_entry(self, blog: str, e: dict) -> dict | None:
        """一覧の1件から、本文を取って Worker に送る形にする。記事ページが消えていたら None。"""
        raw = self.ab.entry_body(blog, e["entry_id"])
        if raw is None:
            return None
        found, who = self.fixes.member(blog, e)
        item = {"member_no": who} if found else {}
        return {
            **item,
            "entry_id": str(e["entry_id"]),
            "blog": blog,
            "theme_id": str(e.get("theme_id") or ""),
            "theme_name": e.get("theme_name") or "",
            "title": e.get("entry_title") or "",
            "published": e.get("entry_created_datetime") or "",
            "body": html_to_text(raw or ""),
            "restricted": False,
            **times(e),
        }

    def import_entries(self, specs: list[tuple[str, str]]):
        """指定した記事だけを取り込む(巡回とは別。誤って消えた記事の取り戻しなど)。
        記事ページから情報を取るので、一覧に載っていなくても入る。取り込み済みなら入れ直す。"""
        excluded = load_exclude()
        noindex: dict[str, bool] = {}
        batch, ok = [], 0
        for blog, eid in specs:
            if blog in excluded:
                log(f"  {blog}/{eid}: 除外リストのブログなので取り込まない")
                continue
            if blog not in noindex:  # 検索エンジンに載せない設定のブログは、巡回と同じく取り込まない
                self.ab.entry_list(blog, 1)
                noindex[blog] = bool(self.ab.noindex.get(blog))
            if noindex[blog]:
                log(f"  {blog}/{eid}: noindex のブログなので取り込まない")
                continue
            page = self.ab.get(f"https://ameblo.jp/{blog}/entry-{eid}.html")
            d = self.ab.init_data(page)
            e = (d or {}).get("entryState", {}).get("entryMap", {}).get(str(eid))
            if not e:
                log(f"  {blog}/{eid}: 記事ページが読めない (HTTP {self.ab.last_status})")
                continue
            if e.get("publish_flg") not in (None, "open"):
                log(f"  {blog}/{eid}: 公開されていない (publish_flg={e.get('publish_flg')!r}) ので取り込まない")
                continue
            e = {**e, "entry_id": eid}
            if self.drop(blog, e):
                log(f"  {blog}/{eid}: 例外指定(fixes.tsv)で取り込まない記事")
                continue
            item = self.fetch_entry(blog, e)
            if item is None:
                log(f"  {blog}/{eid}: 本文が取れない")
                continue
            batch.append(item)
            ok += 1
            log(f"  {blog}/{eid}: 取り込み『{item['title'][:30]}』")
            if len(batch) >= POST_BATCH:
                self.flush(batch)
                batch = []
        self.flush(batch)
        log(f"指定取り込み: {len(specs)} 件のうち {ok} 件")

    def ingest(self, blog: str, metas: list[dict]) -> bool:
        """一覧の記事(メタ情報)の本文を取って送る。途中で予算切れなら False。"""
        ids = [str(e["entry_id"]) for e in metas]
        known = set(self.api.call("POST", "/api/crawl/known", {"ids": ids})["known"]) if ids else set()
        # アメンバー限定などの非公開記事は取り込まない(読みたければアメンバーになれば読める)
        todo = [e for e in metas if str(e["entry_id"]) not in known and e.get("publish_flg") in (None, "open")
                and not self.drop(blog, e)]
        batch = []
        for e in todo:
            if not self.budget_left():
                self.flush(batch)
                return False
            item = self.fetch_entry(blog, e)
            if item is None:
                continue  # 記事ページが消えている
            batch.append(item)
            if len(batch) >= POST_BATCH:
                self.flush(batch)
                batch = []
        self.flush(batch)
        return True

    def flush(self, batch: list[dict]):
        if not batch:
            return
        r = self.api.call("POST", "/api/crawl/entries", {"entries": batch})
        self.inserted += r.get("inserted", 0)

    def update_new(self, blog: str, st: dict):
        """新着分。newest_id より新しい記事を1ページ目から拾う。"""
        newest = int(st.get("newest_id") or 0)
        page, top, fresh, title, total = 1, None, [], None, None
        while self.budget_left():
            got = self.ab.entry_list(blog, page)
            if page == 1 and self.ab.noindex.get(blog):
                # 検索エンジンに載せないと本人が決めているブログは取り込まない。取り込み済みの分も消す
                r = self.api.call("POST", "/api/crawl/purge", {"blog": blog})
                log(f"  {blog}: noindex のため取り込まない(削除 {r.get('deleted', 0)} 件)")
                self.skip.add(blog)
                return
            if got is None:
                log(f"  {blog}: 一覧が取れない(削除/非公開?)")
                return
            entries, paging, title = got
            total = paging.get("total_count", total)
            if not entries:
                break
            if top is None:
                top = int(entries[0]["entry_id"])
            new = [e for e in entries if int(e["entry_id"]) > newest]
            # 読んだページの記事は newest_id 以下でも全部渡す(取り込み済みかは ingest が見る)。
            # 予約投稿は書き始めた時点の番号が付くので、後から公開されると newest_id より小さい番号で
            # 一覧の上の方に出てくる。番号だけで見ると取りこぼす(2026-10 松原ユリヤで実際に起きた)。
            # 読んでいないページに流れたものは、削除チェックの見回り(check_page)で拾う
            fresh += entries
            if not newest or len(new) < len(entries) or page >= int(paging.get("max_page") or 1):
                break  # 初回は1ページ目だけ(残りは遡りで拾う)
            page += 1
        before = self.inserted
        done = self.ingest(blog, list(reversed(fresh)))
        # fresh は「取り込み済みか確かめる候補」(読んだページの全件)なので、実際に入った件数を出す
        if self.inserted > before:
            log(f"  {blog}: 新着 {self.inserted - before} 件")
        if done and top:
            self.api.call("POST", "/api/crawl/blog", {
                "blog": blog, "title": title, "total": total, "newest_id": max(top, newest),
                "cursor_page": None if newest else 2,
            })

    def check_page(self, blog: str, st: dict, persist: bool = True) -> bool:
        """削除チェックを1ページ分。一覧を1ページ目から順に読み直し、
        「前のページの最古ID 〜 このページの最古ID」にあるのに一覧に無い記事を、記事ページを見て確かめる。"""
        page = int(st.get("page") or 1)
        prev_min = st.get("prev_min")
        got = self.ab.entry_list(blog, page)
        if got is None:
            return False
        entries, paging, _ = got
        if entries and page <= int(paging.get("max_page") or 0):
            lo = min(int(e["entry_id"]) for e in entries)
            nxt = {"page": page + 1, "prev_min": lo}
        else:
            lo = 0  # 最後のページの先: それより古い取り込み済み記事は全部一覧から消えたもの
            nxt = {"page": 1, "prev_min": None, "cycle_done": True}
        open_entries = {str(e["entry_id"]): e for e in entries if e.get("publish_flg") in (None, "open")}
        listed = set(open_entries)
        rows = self.api.call("POST", "/api/crawl/range", {"blog": blog, "lo": lo, "hi": prev_min}).get("rows", [])
        stored = [r["id"] for r in rows]

        # 編集: 一覧の last_edit_datetime とこちらの記録を比べる。一覧に載っているので記事は開かずに済む
        #   記録が空 → 日時を記録し始める前に取り込んだ記事。日時だけ書き足す(本文は取り直さない)
        #   記録と違う → 本人が編集した。本文を取り直して上書き
        fill, changed = [], []
        for r in rows:
            e = open_entries.get(r["id"])
            if not e or not e.get("last_edit_datetime"):
                continue
            if not r.get("edited"):
                fill.append({"entry_id": r["id"], **times(e)})
            elif r["edited"] != e["last_edit_datetime"]:
                changed.append(e)
        for k in range(0, len(fill), 100):
            self.api.call("POST", "/api/crawl/meta", {"rows": fill[k:k + 100]})
        batch = []
        for e in changed:
            if not self.budget_left():
                self.flush(batch)
                return False  # 同じページを次回やり直す
            item = self.fetch_entry(blog, e)
            if item:
                batch.append(item)
        self.flush(batch)
        if changed:
            log(f"  {blog}: 編集された記事 {len(batch)} 件を取り直し")
            self.edited += len(batch)

        # 一覧に載っているのに取り込んでいない記事(予約投稿で番号が前後したものなど)を拾う
        if not self.ingest(blog, list(open_entries.values())):
            return False  # 同じページを次回やり直す

        gone, alive = [], []
        marked = {r["id"] for r in rows if r.get("gone")}  # 前に「消えたかも」と印を付けた記事
        for i in stored:
            if i in listed:
                if i in marked:
                    alive.append(i)  # 一覧に戻っている
                continue
            if not self.budget_left():
                return False  # 同じページを次回やり直す
            st_ = self.ab.entry_status(blog, i)
            if st_ == "gone":
                gone.append(i)
                log(f"  {blog}: entry-{i} が見つからない ({self.ab.why})")
            elif st_ == "alive" and i in marked:
                alive.append(i)  # 誤検知だった
        # 1ページ(20件)でこれだけ消えるのは異常。アメブロ側の不調や取得の失敗とみて何もしない
        if len(gone) > MAX_GONE_PER_PAGE:
            log(f"  ! {blog}: 一度に {len(gone)} 件が見つからない。異常とみて印も削除もしない")
            gone = []
        for k in range(0, len(alive), 80):
            self.api.call("POST", "/api/crawl/alive", {"ids": alive[k:k + 80]})
        for k in range(0, len(gone), 80):
            r = self.api.call("POST", "/api/crawl/gone", {"ids": gone[k:k + 80]})
            self.suspect += r.get("marked", 0)
        if alive:
            log(f"  {blog}: 見つからないと印を付けていた記事 {len(alive)} 件は残っていた(誤検知)")
        if gone:
            log(f"  {blog}: 見つからない記事 {len(gone)} 件(印と通知だけ。削除は手動で指示)")
        if persist:   # 毎日の「新しい方だけ」の見回りは、一周の続きの位置を動かさない
            self.api.call("POST", "/api/crawl/check", {"blog": blog, **nxt})
        st.update(nxt)
        return not nxt.get("cycle_done")  # 一周したブログは今回はここまで

    def backfill_page(self, blog: str, st: dict) -> bool:
        """過去記事を1ページ分遡る。まだ続きがあれば True。"""
        page = int(st.get("cursor_page") or 1)
        got = self.ab.entry_list(blog, page)
        if got is None:
            return False
        entries, paging, _ = got
        max_page = int(paging.get("max_page") or 0)
        if not entries or page > max_page:
            self.api.call("POST", "/api/crawl/blog", {"blog": blog, "done": True})
            log(f"  {blog}: 最古まで遡り終えた")
            return False
        if not self.ingest(blog, entries):
            return False  # 予算切れ。同じページを次回やり直す(取り込み済みは known で飛ばす)
        st["cursor_page"] = page + 1
        done = page + 1 > max_page
        self.api.call("POST", "/api/crawl/blog", {
            "blog": blog, "cursor_page": page + 1, "done": done, "total": paging.get("total_count"),
        })
        if done:
            log(f"  {blog}: 最古まで遡り終えた")
        return not done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default=os.environ.get("CRAWL_API"), help="WorkerのURL")
    ap.add_argument("--token", default=os.environ.get("CRAWL_TOKEN"))
    ap.add_argument("--accounts", default=ACCOUNTS_CSV, help="SNSスプシ(accounts)のCSV URLかパス")
    ap.add_argument("--members", default=MEMBERS_CSV, help="メンバースプシ(よみがな)のCSV URLかパス")
    ap.add_argument("--blogs", help="このブログだけ巡回(カンマ区切り。試験用)")
    ap.add_argument("--max-fetch", type=int, default=3000, help="アメブロへのリクエスト上限")
    ap.add_argument("--minutes", type=float, default=50, help="実行時間の上限(分)")
    ap.add_argument("--delay", type=float, default=1.0, help="アメブロへのリクエスト間隔(秒)")
    ap.add_argument("--no-backfill", action="store_true", help="新着だけ見る")
    ap.add_argument("--check-pages", type=int, default=25,
                    help="削除チェック(全ページの一周)で1回に読み直す一覧ページ数(1ページ20件)。"
                         "毎時25ページで全約1万8千ページを30日ほどで一周")
    ap.add_argument("--recent-pages", type=int, default=3,
                    help="1日1回、各ブログの新しい方から読み直す一覧ページ数(編集・削除はたいてい新しい記事で起きる)")
    ap.add_argument("--idle-days", type=int, default=30,
                    help="最後の記事がこれより前のブログは、新着の確認を1日1回にする")
    ap.add_argument("--delete-ids", help="確認して削除する記事ID(カンマ区切り。all なら印の付いた記事を全部)。指定時は削除だけして終わる")
    ap.add_argument("--import-entries",
                    help="この記事だけ取り込んで終わる。「ブログID:記事ID」か記事のURLをカンマ・空白・改行区切りで")
    a = ap.parse_args()
    if not a.api or not a.token:
        ap.error("--api と --token (または CRAWL_API / CRAWL_TOKEN) が必要")
    if a.import_entries:
        specs = []
        for tok in re.split(r"[,\s]+", a.import_entries.strip()):
            m = re.fullmatch(r"(?:https?://ameblo\.jp/)?([A-Za-z0-9_-]+)(?:/entry-|:)(\d+)(?:\.html)?", tok)
            if m and (m.group(1), m.group(2)) not in specs:
                specs.append((m.group(1), m.group(2)))
            elif tok:
                log(f"  読めない指定を飛ばす: {tok}")
        fixes = Fixes(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixes.tsv"))
        cr = Crawler(Api(a.api, a.token), Ameblo(a.delay), a.max_fetch, time.time() + a.minutes * 60, fixes)
        cr.import_entries(specs[:200])
        return
    if a.delete_ids:
        api = Api(a.api, a.token)
        if a.delete_ids.strip().lower() == "all":
            r = api.call("POST", "/api/crawl/delete", {"all": True})
            log(f"印の付いた記事を削除: {r.get('deleted', 0)} 件")
        else:
            ids = [x.strip() for x in a.delete_ids.split(",") if x.strip().isdigit()]
            n = 0
            for k in range(0, len(ids), 80):
                n += api.call("POST", "/api/crawl/delete", {"ids": ids[k:k + 80]}).get("deleted", 0)
            log(f"削除: 指定 {len(ids)} 件のうち {n} 件(印の付いていない記事は消さない)")
        return

    api = Api(a.api, a.token)
    ab = Ameblo(a.delay)
    fixes = Fixes(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixes.tsv"))
    cr = Crawler(api, ab, a.max_fetch, time.time() + a.minutes * 60, fixes)

    members, groups, targets = load_targets(a.accounts)
    kana = load_kana(a.members)
    for mb in members:
        mb["kana"] = kana.get(mb["member_no"], "")
    excluded = load_exclude()
    targets = [t for t in targets if t["blog"] not in excluded]
    used = {t["member_no"] for t in targets}
    members = [m for m in members if m["member_no"] in used]
    only = set(a.blogs.split(",")) if a.blogs else None
    r = api.call("POST", "/api/crawl/targets", {"members": members, "groups": groups, "targets": targets})
    log(f"対象: メンバー{r['members']}人 / 紐づけ{r['targets']}件 (付け直し {r['remapped']})")
    if fixes.theme or fixes.entry or fixes.title or fixes.only:
        r = api.call("POST", "/api/crawl/fix", fixes.payload())
        log(f"例外指定: 取り込まないテーマ {r.get('removed', 0)} / タイトルで付け直し {r.get('retitled', 0)} 件")

    blogs = sorted({t["blog"] for t in targets})
    if only:
        blogs = [b for b in blogs if b in only]
    state = {b["blog"]: b for b in api.call("GET", "/api/crawl/state")["blogs"]}
    for b in sorted(excluded & set(state)):
        r = api.call("POST", "/api/crawl/purge", {"blog": b})
        log(f"除外: {b} のデータを削除 ({r.get('deleted', 0)} 件)")

    # 1日1回の回(JST 4時台)だけ、しばらく書いていないブログの新着と、各ブログの新しい方の見回りをする
    daily = datetime.now(timezone(timedelta(hours=9))).hour == DAILY_HOUR_JST
    idle_before = (datetime.now(timezone(timedelta(hours=9))) - timedelta(days=a.idle_days)).strftime("%Y-%m-%dT%H:%M")
    try:
        quiet = [] if daily else [b for b in blogs if (state.get(b) or {}).get("newest_pub")
                                  and state[b]["newest_pub"] < idle_before]
        log(f"新着チェック: {len(blogs) - len(quiet)} ブログ" +
            (f"（{a.idle_days}日以上書いていない {len(quiet)} ブログは1日1回）" if quiet else ""))
        for b in blogs:
            if not cr.budget_left():
                break
            if b in quiet:
                continue
            cr.update_new(b, state.setdefault(b, {"blog": b}))

        blogs = [b for b in blogs if b not in cr.skip]

        # 削除チェック: 取り込み済みのブログを1ページずつ順番に
        checks = {c["blog"]: c for c in api.call("GET", "/api/crawl/checks")["checks"]}
        have = [b for b in blogs if int((state.get(b) or {}).get("ingested") or 0) > 0]
        left = a.check_pages
        while have and left > 0 and cr.budget_left():
            for b in list(have):
                if left <= 0 or not cr.budget_left():
                    break
                left -= 1
                if not cr.check_page(b, checks.setdefault(b, {"blog": b})):
                    have.remove(b)
        log(f"削除チェック: {a.check_pages - left} ページ確認 / 消えたかも(新たに印を付けた) {cr.suspect} 件")
        if daily:
            n = 0
            for b in [b for b in blogs if int((state.get(b) or {}).get("ingested") or 0) > 0]:
                tmp = {"page": 1, "prev_min": None}
                for _ in range(a.recent_pages):
                    if not cr.budget_left():
                        break
                    n += 1
                    if not cr.check_page(b, tmp, persist=False):
                        break
            log(f"新しい方の見回り: {n} ページ（各ブログ {a.recent_pages} ページまで）")

        if not a.no_backfill:
            state = {b["blog"]: b for b in api.call("GET", "/api/crawl/state")["blogs"]}
            pending = [b for b in blogs if b in state and not state[b].get("done")]
            log(f"遡り: 残り {len(pending)} ブログ")
            while pending and cr.budget_left():
                nxt = []
                for b in pending:  # 1ページずつ順番に。全員が少しずつ埋まっていく
                    if not cr.budget_left():
                        nxt.append(b)
                        break
                    if cr.backfill_page(b, state[b]):
                        nxt.append(b)
                pending = nxt
    except DbLimit as e:
        # 無料枠の上限。失敗扱いにせず終わる(Paidにするか翌日になれば次の実行で続きから)
        log(f"D1の上限に当たったので今回はここまで: {e}")

    log(f"終了: 取得 {ab.fetches} 回 / 新規取り込み {cr.inserted} 件 / 編集 {cr.edited} 件 / 消えたかも(印) {cr.suspect} 件")


if __name__ == "__main__":
    main()
