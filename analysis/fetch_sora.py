"""sora8877 のアーカイブから、2019年6月の(記事番号, 公開日時)を集める。nobu630 の急増の裏付け用。名乗って2秒に1回。"""
import json, re, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
out = []
for ym, pgs in [("201906", (1, 2, 3, 4)), ("201905", (1,))]:
    for pg in pgs:
        req = urllib.request.Request(f"https://ameblo.jp/sora8877/archive{pg}-{ym}.html", headers={"User-Agent": UA})
        try:
            h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        except Exception as e:
            print(ym, pg, "err", e, flush=True); time.sleep(2); continue
        ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
        for i, d in zip(ids, dts): out.append({"id": int(i), "date": d[:16].replace("T", " ")})
        print(ym, pg, len(ids), flush=True); time.sleep(2)
json.dump(out, open("sora_points.json", "w"))
