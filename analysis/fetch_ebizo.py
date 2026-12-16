"""市川(ebizo-ichikawa)のアーカイブから、跳ねた期間の(記事番号, 公開日時)を集める。名乗って2秒に1回。"""
import json, re, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
months = ([(2013, m) for m in range(8, 13)] + [(2014, 1), (2014, 2)] +
          [(2019, m) for m in range(5, 13)] + [(2020, m) for m in range(1, 4)] +
          [(2025, m) for m in range(3, 13)])
out = []
for y, m in months:
    ym = f"{y}{m:02d}"
    req = urllib.request.Request(f"https://ameblo.jp/ebizo-ichikawa/archive1-{ym}.html", headers={"User-Agent": UA})
    try:
        h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    except Exception as e:
        print(ym, "err", e, flush=True); time.sleep(2); continue
    ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
    for i, d in zip(ids, dts): out.append({"ym": f"{y}-{m:02d}", "id": int(i), "date": d[:16].replace("T", " ")})
    print(ym, len(ids), flush=True); time.sleep(2)
json.dump(out, open("ebizo_points.json", "w"))
