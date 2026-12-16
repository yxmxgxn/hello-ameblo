"""月ごとの先頭付近の(記事番号, 公開日時)を自サイトAPIから集める。1リクエスト/秒。"""
import json, sys, time, urllib.request
from datetime import date
BASE = "https://ameblo.karin-archive.com/api/search?act=0&order=old&from=%s&to=%s"
out = []
y, m = 2010, 1
while (y, m) <= (2026, 12):
    ym = f"{y}-{m:02d}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(BASE % (ym, ym), headers={"User-Agent": "Mozilla/5.0 (research script)"}), timeout=15) as r:
                res = json.load(r)["results"]
            break
        except Exception as e:
            print("retry", ym, e, file=sys.stderr); time.sleep(5); res = []
    for r in res:
        out.append({"ym": ym, "id": int(r["id"]), "date": r["date"], "blog": r["blog"]})
    print(ym, len(res), flush=True)
    json.dump(out, open("monthly_points.json", "w"), ensure_ascii=False)
    time.sleep(1)
    m += 1
    if m > 12: y, m = y + 1, 1
json.dump(out, open("monthly_points.json", "w"), ensure_ascii=False)
