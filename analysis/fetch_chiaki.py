"""chiaki1007akie のアーカイブから、2013年10月〜2014年1月の(記事番号, 公開日時)を集める。名乗って2秒に1回。"""
import json, re, sys, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
months = sys.argv[1].split(","); pgs = range(1, int(sys.argv[2]) + 1); out_name = sys.argv[3]
out = []
for ym in months:
    for pg in pgs:
        req = urllib.request.Request(f"https://ameblo.jp/chiaki1007akie/archive{pg}-{ym}.html", headers={"User-Agent": UA})
        try:
            h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        except Exception as e:
            print(ym, pg, "err", e, flush=True); time.sleep(2); continue
        ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
        for i, d in zip(ids, dts): out.append({"id": int(i), "date": d[:16].replace("T", " ")})
        print(ym, pg, len(ids), flush=True); time.sleep(2)
json.dump(out, open(out_name, "w"))
