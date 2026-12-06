"""リンク集(public/links.html)を、SNS一覧スプシから作り直す。

    python crawler/make_links.py            # public/links.html を書き換える
    python crawler/make_links.py --check    # 書き換えずに、いまの内容と同じかだけ見る(違えば終了コード 1)

並びは hello-insta / hello-tiktok の /links と同じ:
  現役グループ(グループ順→加入順=スプシの番号順) → J.P ROOM → UP-FRONT CREATE → UP-FRONT PROMOTION → その他のOG(あいうえお順)
名前を押すと、ブログ(グループのブログは、その人のテーマ)に移る。名前の下の小さい行は、ブログの名前。
ブログの名前は link_titles.json(URL → 名前)から。入っていないものは、ブログから取って足す。
(OG の見出しと人の順番は、hello-insta の crawler/fetch.py の OG_ORDER と、crawl.py の OG_GROUPS を合わせる)
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import os
import re
import sys
import unicodedata
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import crawl  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LINKS_HTML = os.path.join(HERE, "..", "public", "links.html")
TITLES_JSON = os.path.join(HERE, "link_titles.json")

# 現役グループ(affiliation → 見出し。この順が並び順)は、3サイト共通の「グループ用シート」(縦持ち: 番号・名前・かな・サービス・account)から読む。
# このサイトでは、グループの見出しの順番だけを使う(公式アカウントなどは、アメブロにはない)
GROUPS_CSV = (
    "https://docs.google.com/spreadsheets/d/e/"
    "2PACX-1vS7zVX-GcZhARaYFCFwkoKvtapNqcG3aZ8EwEE87VxPSpMGBRk-Wca3EVkcX9hEh4MX0CVY4G6m68SE/pub"
    "?gid=1209843928&single=true&output=csv"
)


def load_groups(service: str = "ameblo", src: str | None = None):
    """グループ用シートから (GROUPS, GROUP_OFFICIAL, EXTRA_ACCOUNTS) を作る。service はこのサイトのサービス名の列の値。
    1つの対象は、番号が同じ行のまとまり。サービスが「グループ」の行があれば現役グループ、なければ、その他のアカウント。
    サービスが「見出し」の行の account が、一覧の見出しの文字。"""
    if src is None:
        with urllib.request.urlopen(GROUPS_CSV, timeout=60) as res:
            text = res.read().decode("utf-8")
    else:
        text = open(src, encoding="utf-8").read()
    ents: dict[int, dict] = {}
    for r in list(csv.reader(io.StringIO(text)))[1:]:
        r = [c.strip() for c in r] + [""] * 5
        no, name, _kana, svc, acc = r[:5]
        if not no.isdigit() or not svc:
            continue
        e = ents.setdefault(int(no), {"name": name, "slug": "", "head": "", "acc": []})
        if not e["name"] and name:
            e["name"] = name
        if svc == "グループ":
            e["slug"] = acc
        elif svc == "見出し":
            e["head"] = acc
        elif svc == service and acc:
            e["acc"].append(acc.strip("/").lstrip("@"))
    groups, official, extra = {}, {}, {}
    for no in sorted(ents):
        e = ents[no]
        if not e["head"]:
            raise SystemExit(f"グループ用シート: 番号 {no}({e['name']})に「見出し」の行がありません")
        if e["slug"]:
            groups[e["slug"]] = e["head"]
            if e["acc"]:
                official[e["slug"]] = e["acc"][0]
        else:
            for acc in e["acc"]:
                extra[acc] = (e["name"], e["head"])
    return groups, official, extra


_groups_cache: dict[str, tuple] = {}


def group_sheet(service: str = "ameblo"):
    if service not in _groups_cache:
        _groups_cache[service] = load_groups(service)
    return _groups_cache[service]


OG_SECTIONS = ["J.P ROOM", "UP-FRONT CREATE", "UP-FRONT PROMOTION", "その他のOG"]
OG_NO = {"J.P ROOM": 101, "UP-FRONT CREATE": 102}   # crawl.OG_GROUPS のキー


def gojuon(kana: str) -> tuple[str, str]:
    hira = "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in kana)
    plain = "".join(c for c in unicodedata.normalize("NFD", hira) if c not in "゙゚")
    return (plain, hira)


def load_members(src: str) -> list[dict]:
    rows = list(csv.reader(io.StringIO(crawl._read_csv(src))))[1:]
    members: dict[int, dict] = {}
    for r in rows:
        r = [c.strip() for c in r] + [""] * 5
        no, name, platform, bid, theme = r[:5]
        if not no.isdigit() or not platform:
            continue
        m = members.setdefault(int(no), {"num": int(no), "name": name, "aff": "", "kana": "", "blogs": []})
        if not m["name"] and name:
            m["name"] = name
        if not bid and re.fullmatch(r"[ぁ-ゖァ-ヺー・]+", platform):
            m["kana"] = platform
        elif platform == "affiliation":
            m["aff"] = bid
        elif platform in ("ameblo", "ameblo_g") and bid:
            mm = re.match(r"(?:https?://ameblo\.jp/)?([\w-]+)(?:/theme-(\d+)\.html)?", bid)
            if not mm:
                continue
            blog, th = mm.group(1), (theme if platform == "ameblo_g" else "") or (mm.group(2) or "")
            if platform == "ameblo_g" and not th:
                continue   # テーマ不明のグループブログは、誰の記事か決められない(取り込みと同じ)
            url = f"https://ameblo.jp/{blog}/" + (f"theme-{th}.html" if th else "")
            if url not in m["blogs"]:
                m["blogs"].append(url)
    return [m for m in members.values() if m["blogs"]]


def sections(members: list[dict]) -> list[tuple[str, list[dict]]]:
    og_of = {re.sub(r"\s", "", n): sec for sec, no in OG_NO.items() for n in crawl.OG_GROUPS[no]}
    GROUPS = group_sheet()[0]
    order = list(GROUPS)
    picked = []
    for m in members:
        if m["aff"] in GROUPS:
            picked.append(((0, order.index(m["aff"]), m["num"]), GROUPS[m["aff"]], m))
            continue
        key = re.sub(r"\s", "", m["name"])
        sec = og_of.get(key)
        if sec:
            pos = crawl.OG_GROUPS[OG_NO[sec]].index(next(n for n in crawl.OG_GROUPS[OG_NO[sec]] if re.sub(r"\s", "", n) == key))
        elif m["aff"] == crawl.UPFRONT_PROMOTION_AFF:
            sec, pos = "UP-FRONT PROMOTION", m["num"]
        else:
            sec, pos = "その他のOG", gojuon(m["kana"] or m["name"])
        picked.append(((1, OG_SECTIONS.index(sec), pos), sec, m))
    out: dict[str, list[dict]] = {}
    for _, sec, m in sorted(picked, key=lambda t: t[0]):
        out.setdefault(sec, []).append(m)
    return list(out.items())


def blog_title(ab, url: str) -> str:
    blog = url.split("/")[3]
    r = ab.entry_list(blog, 1)
    t = (r[2] if r else "") or blog
    return re.sub(r"\s*Powered by Ameba\s*$", "", t, flags=re.I).strip()


def render(secs, titles: dict[str, str], today: datetime) -> str:
    n = sum(len(m["blogs"]) for _, ms in secs for m in ms)
    esc = lambda s: html.escape(s, quote=True)   # noqa: E731
    out = ['<main class="doc">', '  <p class="doc-lead">',
           f"    このサイトが収録しているアメブロの一覧です。名前を押すと、その人のブログ(グループのブログは、その人のテーマ)に移ります（{n} ブログ）。", "  </p>"]
    for sec, ms in secs:
        out += ["", f"  <h2>{esc(sec)}</h2>", '  <ul class="acc">']
        for m in ms:
            for u in m["blogs"]:
                t = titles.get(u, "")
                sub = f' <span class="at">{esc(t)}</span>' if t else ""
                out.append(f'    <li><a href="{u}" target="_blank" rel="noopener noreferrer">{esc(m["name"])}</a>{sub}</li>')
        out.append("  </ul>")
    out += ["", f'  <p class="note">この一覧は、SNS一覧のスプシから作っています（crawler/make_links.py）。最終更新：{today.year}年{today.month}月{today.day}日</p>', "</main>"]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--accounts", default=crawl.ACCOUNTS_CSV)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="link_titles.json に無いブログ名を、取りにいかない")
    a = ap.parse_args()
    secs = sections(load_members(a.accounts))
    titles = json.load(open(TITLES_JSON, encoding="utf-8"))
    missing = [u for _, ms in secs for m in ms for u in m["blogs"] if u not in titles]
    if missing and not a.no_fetch:
        ab = crawl.Ameblo(1.0)
        for u in missing:
            titles[u] = blog_title(ab, u)
            print("  + ブログ名を足した:", u, titles[u])
        json.dump(titles, open(TITLES_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
    jst = timezone(timedelta(hours=9))
    page = open(LINKS_HTML, encoding="utf-8").read()
    old_note = re.search(r"最終更新：(\d+)年(\d+)月(\d+)日", page)
    today = datetime.now(jst)
    new = render(secs, titles, today)
    body = re.sub(r"<main class=\"doc\">.*?</main>", lambda _: new, page, count=1, flags=re.S)
    if a.check:
        # 日付だけの違いは見ない
        strip = lambda s: re.sub(r"最終更新：\d+年\d+月\d+日", "", s)   # noqa: E731
        same = strip(body) == strip(page)
        print("同じ" if same else "違う(make_links.py を実行して、links.html を作り直してください)")
        sys.exit(0 if same else 1)
    if re.sub(r"最終更新：\d+年\d+月\d+日", "", body) == re.sub(r"最終更新：\d+年\d+月\d+日", "", page) and old_note:
        print("変更なし")
        return
    open(LINKS_HTML, "w", encoding="utf-8").write(body)
    print("書いた:", LINKS_HTML, f"({sum(len(ms) for _, ms in secs)} 人)")


if __name__ == "__main__":
    main()
