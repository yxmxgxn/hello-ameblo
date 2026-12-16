"""2004-10〜2026-12 の月ごとの点をつなげて、1時間あたりの新規記事番号の増えを出す。
  2004-10〜2006-07: yugure(外れ値除去済み)  2006-08〜2009-12: 自サイト(取り込み済みの kobayashi-azusa を除く)
  2010-01〜: 自サイト  各月は、点の(時刻, 番号)の中央値を1点にする。"""
import json, csv, statistics as st
from datetime import datetime
T = lambda s: datetime.strptime(s[:16], "%Y-%m-%d %H:%M").timestamp() / 3600
pts = {}  # ym -> [(t, id, src)]
for i, s in json.load(open("yugure_clean.json")):
    if s[:7] < "2006-08": pts.setdefault(s[:7], []).append((T(s), i, "yugure"))
for r in json.load(open("early_points.json")):
    if r["ym"] >= "2006-08" and not (r["blog"] == "kobayashi-azusa" and r["ym"] <= "2009-02"):
        pts.setdefault(r["ym"], []).append((T(r["date"]), r["id"], "hp"))
for r in json.load(open("monthly_points.json")):
    pts.setdefault(r["ym"], []).append((T(r["date"]), r["id"], "hp"))
rows = []
for ym in sorted(pts):
    p = pts[ym]
    rows.append(dict(ym=ym, n=len(p), t=st.median(x[0] for x in p), id=st.median(x[1] for x in p), src=p[0][2]))
for a, b in zip(rows, rows[1:]):
    b["per_hour"] = (b["id"] - a["id"]) / (b["t"] - a["t"])
for k, r in enumerate(rows):  # 前後3か月で均した増え(ぶれの大きい初期用)
    lo, hi = max(0, k - 1), min(len(rows) - 1, k + 1)
    r["smooth"] = (rows[hi]["id"] - rows[lo]["id"]) / (rows[hi]["t"] - rows[lo]["t"])
with open("combined_monthly.csv", "w", newline="") as f:
    w = csv.writer(f); w.writerow(["ym", "source", "points", "median_id", "per_hour", "per_hour_smooth3", "per_month_est"])
    for r in rows:
        ph = r.get("per_hour", 0)
        w.writerow([r["ym"], r["src"], r["n"], int(r["id"]), round(ph), round(r["smooth"]), round(ph * 730)])
print(len(rows), rows[0]["ym"], rows[-1]["ym"])
neg = [r["ym"] for r in rows if r.get("per_hour", 1) < 0]; print("negative:", neg)
pk = max(rows[1:], key=lambda r: r["smooth"]); print("peak(smooth)", pk["ym"], round(pk["smooth"]))
