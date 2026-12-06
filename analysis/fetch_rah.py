"""rah のアーカイブから、2004-10〜2006-07 の(記事番号, 公開日時)を集める。yugure との突き合わせ用。名乗って2秒に1回。"""
import json, re, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
out = []
for y, m in [(2004, mm) for mm in range(9, 13)] + [(2005, mm) for mm in range(1, 13)] + [(2006, mm) for mm in range(1, 8)]:
    ym = f"{y}{m:02d}"
    req = urllib.request.Request(f"https://ameblo.jp/rah/archive1-{ym}.html", headers={"User-Agent": UA})
    try:
        h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
    except Exception as e:
        print(ym, "err", e, flush=True); time.sleep(2); continue
    ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
    for i, d in zip(ids, dts): out.append({"id": int(i), "date": d[:16].replace("T", " ")})
    print(ym, len(ids), flush=True); time.sleep(2)
json.dump(out, open("rah_points.json", "w"))
