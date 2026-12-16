import json, sys, time, urllib.request
BASE = "https://ameblo.karin-archive.com/api/search?act=0&order=old&from=%s&to=%s"
out = []
for y in range(2004, 2010):
    for m in range(1, 13):
        ym = f"{y}-{m:02d}"
        try:
            req = urllib.request.Request(BASE % (ym, ym), headers={"User-Agent": "Mozilla/5.0 (research script)"})
            res = json.load(urllib.request.urlopen(req, timeout=15))["results"]
        except Exception as e:
            print("err", ym, e, flush=True); res = []
        for r in res: out.append({"ym": ym, "id": int(r["id"]), "date": r["date"], "blog": r["blog"]})
        print(ym, len(res), flush=True)
        json.dump(out, open("early_points.json", "w"), ensure_ascii=False)
        time.sleep(1)
