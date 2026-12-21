"""スタッフブログ(staff)のアーカイブから、山の前後の記事の見出しを集める。名乗って2秒に1回。"""
import json, re, sys, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
out = []
for ym in sys.argv[1].split(","):
    for pg in (1, 2):
        req = urllib.request.Request(f"https://ameblo.jp/staff/archive{pg}-{ym}.html", headers={"User-Agent": UA})
        try:
            h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        except Exception as e:
            print(ym, pg, "err", e, flush=True); time.sleep(2); continue
        ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
        tts = re.findall(r'"entry_title":"([^"]*)"', h)
        for i, d, t in zip(ids, dts, tts): out.append({"id": int(i), "date": d[:16].replace("T", " "), "title": t})
        print(ym, pg, len(ids), flush=True); time.sleep(2)
json.dump(out, open(sys.argv[2], "w"), ensure_ascii=False)
