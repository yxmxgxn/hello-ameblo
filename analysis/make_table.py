"""月ごとの点(先頭30件の中央値)から、1時間あたりの新規記事番号の増えと月間の増えを出す。"""
import json, statistics as st, csv
from datetime import datetime
d = json.load(open("monthly_points.json"))
by = {}
for r in d: by.setdefault(r["ym"], []).append(r)
rows = []
for ym in sorted(by):
    pts = by[ym]
    t = [datetime.strptime(r["date"], "%Y-%m-%d %H:%M").timestamp()/3600 for r in pts]
    ids = [r["id"] for r in pts]
    rows.append(dict(ym=ym, n=len(pts), t=st.median(t), id=st.median(ids),
                     span_h=(max(t)-min(t)), blogs=len({r["blog"] for r in pts})))
for a, b in zip(rows, rows[1:]):
    b["per_hour"] = (b["id"]-a["id"])/(b["t"]-a["t"])
    b["per_month"] = b["per_hour"]*730
with open("monthly_table.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["ym","points","blogs","span_hours","median_id","per_hour","per_month_est"])
    for r in rows:
        w.writerow([r["ym"], r["n"], r["blogs"], round(r["span_h"],1), int(r["id"]), round(r.get("per_hour",0)), round(r.get("per_month",0))])
for r in rows:
    flag = " <少/偏り" if r["n"]<30 or r["blogs"]<=2 or r["span_h"]>240 else ""
    if "per_hour" in r and (r["ym"].endswith(("-01","-07")) or flag or r["per_hour"]<0):
        print(r["ym"], r["n"], r["blogs"], round(r["span_h"]), round(r["per_hour"]), flag, "NEG" if r["per_hour"]<0 else "")
