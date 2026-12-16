"""監査役の独立計算：元データ（raw_races.pkl）から、抜き取った馬の特徴量を純粋な Python で計算し、保存された特徴量と比べる。
開発者のコード（features.py など）は import しない。使う情報は「そのレースの開催日より前」だけ（基準タイムは四半期の初日より前）。"""
import sys, re, glob, math, pickle, bisect, collections, datetime, numpy as np, pandas as pd
R = pickle.load(open("/tmp/audit4/raw_races.pkl", "rb"))
FEAT = sys.argv[1] if len(sys.argv) > 1 else sorted(glob.glob("/tmp/research/feat_asof_*.pkl"))[-1]
DF = pd.read_pickle(FEAT); print("特徴量ファイル", FEAT, DF.shape); print("列", list(DF.columns))
NS = int(sys.argv[2]) if len(sys.argv) > 2 else 400
def surf(r):
    nm = r.get("name") or ""
    return "障害" if ("障害" in nm or "ジャンプ" in nm or "障害" in (r.get("course_detail") or "")) else (r.get("surface") or "不明")
def secs(t):
    if not t: return None
    m = re.match(r"(?:(\d+):)?(\d+)\.(\d)", t)
    return None if not m else int(m.group(1) or 0) * 60 + int(m.group(2)) + int(m.group(3)) / 10
def D(s): return datetime.date(int(s[:4]), int(s[4:6]), int(s[6:]))
def q0(d): return d[:4] + "%02d01" % ((int(d[4:6]) - 1) // 3 * 3 + 1)
races = sorted((r for r in R.values() if r["date"] <= "20261113"), key=lambda r: (r["date"], r["id"]))
KEY = collections.defaultdict(list)     # (jcd,surf,dist) -> [(date,time,f3)] 完走・平地
DAY = collections.defaultdict(list)     # (date,jcd,surf) -> [(key,time,f3)]
HIST = collections.defaultdict(list)    # hid -> [(date, rid, no)] 取消・除外を除く
JK = collections.defaultdict(list)      # jockey -> [(date, win)]
RUN = {}
for r in races:
    s = surf(r); k = (r["jcd"], s, r.get("distance")); n = len(r["runners"])
    for x in r["runners"]:
        t = secs(x.get("time")); ok = x.get("pos") is not None and t is not None and s != "障害"
        RUN[(r["id"], x["no"])] = dict(date=r["date"], key=k, surf=s, dist=r.get("distance"), pos=x.get("pos"), time=t, f3=x.get("f3"), ok=ok, n=n, corner=x.get("corner"), ptxt=x.get("pos_text"))
        if ok: KEY[k].append((r["date"], t, x.get("f3"))); DAY[(r["date"], r["jcd"], s)].append((k, t, x.get("f3")))
        if x.get("pos_text") in ("取消", "除外"): continue
        if x.get("hid"): HIST[x["hid"]].append((r["date"], r["id"], x["no"]))
        j = (x.get("jockey") or "").lstrip("▲△☆★◇ ")
        if j: JK[j].append((r["date"], 1 if x.get("pos") == 1 else 0))
_b = {}
def base(k, q):
    if (k, q) not in _b:
        v = [(t, f) for d, t, f in KEY.get(k, []) if d < q]
        if len(v) < 30: _b[(k, q)] = None
        else:
            ts = [t for t, f in v]; fs = [f for t, f in v if f is not None]
            _b[(k, q)] = (float(np.median(ts)), float(np.std(ts, ddof=1)), float(np.median(fs)) if fs else None, float(np.std(fs, ddof=1)) if len(fs) > 1 else None)
    return _b[(k, q)]
_v = {}
def dayvar(date, jcd, s):
    if (date, jcd, s) not in _v:
        q = q0(date); tz = []; fz = []
        for k, t, f in DAY.get((date, jcd, s), []):
            b = base(k, q)
            if b is None or not b[1]: continue
            z = (t - b[0]) / b[1]
            if -4 <= z <= 4:
                tz.append(z)
                if f is not None and b[2] is not None and b[3]: fz.append((f - b[2]) / b[3])
        _v[(date, jcd, s)] = (float(np.median(tz)) if tz else None, float(np.median(fz)) if fz else None)
    return _v[(date, jcd, s)]
def fig(rid, no):
    x = RUN[(rid, no)]
    if not x["ok"]: return None, None
    b = base(x["key"], q0(x["date"]))
    if b is None: return None, None
    tv, fv = dayvar(x["date"], x["key"][0], x["surf"])
    if tv is None or not b[1]: g = None
    else: g = max(-5, min(5, -((x["time"] - b[0]) / b[1] - tv)))
    if x["f3"] is None or b[2] is None or not b[3] or fv is None: g3 = None
    else: g3 = max(-5, min(5, -((x["f3"] - b[2]) / b[3] - fv)))
    return g, g3
BYID = {r["id"]: r for r in races}
def mine(rid, no):
    r = BYID[rid]; x = next(y for y in r["runners"] if y["no"] == no); d = r["date"]; s = surf(r)
    past = [p for p in HIST.get(x.get("hid"), []) if p[0] < d][-10:] if x.get("hid") else []
    P = [RUN[(a, b)] for _, a, b in past]; ids = [(a, b) for _, a, b in past]
    same = [i for i, p in enumerate(P) if p["surf"] == s]; pool = same if same else list(range(len(P)))
    fg = [fig(*ids[i]) for i in pool[-3:]]; figs = [a for a, b in fg if a is not None]; f3s = [b for a, b in fg if b is not None]
    posr = [(p["pos"] - 1) / max(1, p["n"] - 1) for p in P[-3:] if p["pos"] is not None]
    c1 = []
    for p in P[-5:]:
        m = re.match(r"(\d+)", p["corner"] or "")
        if m: c1.append((int(m.group(1)) - 1) / max(1, p["n"] - 1))
    j = (x.get("jockey") or "").lstrip("▲△☆★◇ "); dd = D(d)
    jr = [w for t, w in JK.get(j, []) if t < d and (dd - D(t)).days <= 365]
    nan = float("nan")
    return dict(runs=len(P), debut=0.0 if P else 1.0, days=math.log1p((dd - D(P[-1]["date"])).days) if P else nan,
                fig_last=figs[-1] if figs else nan, fig_best=max(figs) if figs else nan, fig_mean=float(np.mean(figs)) if figs else nan,
                f3_last=f3s[-1] if f3s else nan, f3_best=max(f3s) if f3s else nan, pos_last=posr[-1] if posr else nan, pos_mean=float(np.mean(posr)) if posr else nan,
                front=float(np.mean(c1)) if c1 else nan, dist_chg=(r["distance"] - P[-1]["dist"]) / 400 if P and r.get("distance") and P[-1]["dist"] else nan,
                surf_new=1.0 if P and not same else 0.0, jk_rate=(sum(jr) + 0.35) / (len(jr) + 5), jk_n=math.log1p(len(jr)))
COLS = ["runs", "debut", "days", "fig_last", "fig_best", "fig_mean", "f3_last", "f3_best", "pos_last", "pos_mean", "front", "dist_chg", "surf_new", "jk_rate", "jk_n"]
rng = np.random.default_rng(404)
# 抜き取り：全期間から無作為、四半期の初日・初週のレース、データの少ない初期、取消・除外や中止の経歴がある馬
samp = list(rng.choice(len(DF), NS, replace=False))
qstart = DF.index[(DF.date.str[6:].astype(int) <= 7) & (DF.date.str[4:6].isin(["01", "04", "07", "10"]))]; samp += list(rng.choice(qstart, min(150, len(qstart)), replace=False))
qend = DF.index[(DF.date.str[6:].astype(int) >= 24) & (DF.date.str[4:6].isin(["03", "06", "09", "12"]))]; samp += list(rng.choice(qend, min(100, len(qend)), replace=False))
early = DF.index[DF.date < "20171001"]; samp += list(rng.choice(early, min(100, len(early)), replace=False))
worst = collections.defaultdict(float); bad = collections.Counter(); nn = collections.Counter(); ex = []
for i in samp:
    row = DF.loc[i]; m = mine(row.rid, int(row.no))
    for c in COLS:
        a, b = float(row[c]), float(m[c])
        if a != a and b != b: nn[c + " 両方欠け"] += 1; continue
        if (a != a) != (b != b) or abs(a - b) > 1e-9:
            bad[c] += 1
            if len(ex) < 12: ex.append((row.rid, int(row.no), c, a, b))
        else: worst[c] = max(worst[c], abs(a - b))
print(f"抜き取り {len(samp)} 頭（無作為{NS}＋四半期初週{min(150,len(qstart))}＋四半期末{min(100,len(qend))}＋2017年9月まで{min(100,len(early))}）")
print("不一致の数", dict(bad) or "なし"); print("一致した中の最大差", {k: float(f"{v:.1e}") for k, v in worst.items()}); print("両方欠け", dict(nn)); print("不一致の例", ex)
# レース内の標準化と人気の確率（抜き取りレース）
FE = ["fig_last", "fig_best", "fig_mean", "f3_last", "f3_best", "pos_last", "pos_mean", "front", "days", "dist_chg", "cls_chg", "surf_new", "debut", "runs_log", "jk_rate", "weight", "body_diff", "age", "female"]
wz = 0; wl = 0; nr = 0; cntbad = 0
for rid in rng.choice(DF.rid.unique(), 300, replace=False):
    g = DF[DF.rid == rid]; r = BYID[rid]; of = r.get("odds_final") or {}
    exp = sorted(x["no"] for x in r["runners"] if str(x["no"]) in of and of[str(x["no"])].get("win") and of[str(x["no"])]["win"] > 0)
    if sorted(g.no.tolist()) != exp: cntbad += 1; continue
    inv = np.array([1 / of[str(n)]["win"] for n in g.no]); lp = np.log(inv / inv.sum()); wl = max(wl, float(np.abs(lp - g.logp_mkt.values).max()))
    raw = {x["no"]: x for x in r["runners"]}
    for c in FE:
        if c == "runs_log": v = np.log1p(g["runs"].values.astype(float))
        elif c == "female": v = np.array([1.0 if (raw[n].get("sexage") or "")[:1] == "牝" else 0.0 for n in g.no])
        elif c == "weight": v = np.array([np.nan if raw[n].get("weight") is None else float(raw[n]["weight"]) for n in g.no])
        elif c == "body_diff": v = np.array([np.nan if raw[n].get("body_diff") is None else float(raw[n]["body_diff"]) for n in g.no])
        elif c == "age":
            v = np.array([float(raw[n]["sexage"][1:]) if (raw[n].get("sexage") or "")[1:].isdigit() else np.nan for n in g.no])
        else: v = g[c].values.astype(float)
        ok = ~np.isnan(v); z = np.zeros(len(v))
        if ok.sum() >= 2:
            sd = np.std(v[ok], ddof=1)
            if sd > 1e-9: z[ok] = np.clip((v[ok] - v[ok].mean()) / sd, -4, 4)
        wz = max(wz, float(np.abs(z - g["z_" + c].values).max()))
    nr += 1
print(f"標準化・人気の確率：{nr}レースで z の最大差 {wz:.1e}、logp_mkt の最大差 {wl:.1e}、出走表（確定単勝のある馬）と行が合わないレース {cntbad}")
# 指数の欠け（基準が作れない時期）
DF["ym"] = DF.date.str[:6]; e = DF.groupby(DF.date.str[:4] + "Q" + ((DF.date.str[4:6].astype(int) - 1) // 3 + 1).astype(str)).apply(lambda g: pd.Series(dict(行=len(g), fig_last欠け=round(g.fig_last.isna().mean(), 3), 既走馬でfig_last欠け=round(g[g.runs > 0].fig_last.isna().mean(), 3))))
print(e.head(14).T.to_string()); print(e.tail(4).T.to_string())
print("cls の分布", DF.drop_duplicates("rid").cls.value_counts(dropna=False).to_dict())
print("odds<=0 の行", int((DF.odds <= 0).sum()), "pos 欠け（中止等）の行", int(DF.pos.isna().sum()), "ptxt", DF[DF.pos.isna()].ptxt.value_counts().to_dict())
