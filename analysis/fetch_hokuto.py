"""北斗晶(hokuto-akira)のアーカイブから、2019年の山の始まりを細かく見るための点を集める。名乗って2秒に1回。"""
import json, re, time, urllib.request
UA = "hello-ameblo-research/0.1 (small-scale id sampling)"
out = []
for ym in ["201904", "201905", "201906", "201907", "201908"]:
    for pg in (1, 2):
        req = urllib.request.Request(f"https://ameblo.jp/hokuto-akira/archive{pg}-{ym}.html", headers={"User-Agent": UA})
        try:
            h = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
        except Exception as e:
            print(ym, pg, "err", e, flush=True); time.sleep(2); continue
        ids = re.findall(r'"entry_id":(\d+)', h); dts = re.findall(r'"entry_created_datetime":"([^"]+)"', h)
        for i, d in zip(ids, dts): out.append({"id": int(i), "date": d[:16].replace("T", " ")})
        print(ym, pg, len(ids), flush=True); time.sleep(2)
json.dump(out, open("hokuto_points.json", "w"))
