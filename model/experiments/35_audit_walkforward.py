"""全面監査B：年ごとの時系列検証（3連複の本番ルール、100円均等）。各年はその前の最大39か月だけで学習。"""
import sys, pickle, base64, warnings, time, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/keiyomi/model")
import pl, exotic as X, prod
from scipy.optimize import minimize
C = "/tmp/ten/"
races = pickle.load(open(C + "races.pkl", "rb")); EX = pickle.load(open(C + "ex.pkl", "rb"))
df = pd.read_pickle(C + "df.pkl"); df = df[df.date <= "20261113"]
byid = {r["id"]: r for r in races}
G = {rid: g for rid, g in df.groupby("rid", sort=False)}
FOLDS = [("F1", "20170301", "20190531", "20190601", "20200531"), ("F2", "20170301", "20200531", "20200601", "20210531"),
         ("F3", "20180301", "20210531", "20210601", "20220531"), ("F4", "20190301", "20220531", "20220601", "20230531"),
         ("F5", "20200301", "20230531", "20230601", "20240531"), ("F6", "20210301", "20240531", "20240601", "20250531"),
         ("F7", "20220301", "20250531", "20250601", "20260531"), ("F8", "20220301", "20250531", "20260601", "20261113")]

def arrays(rid, W3, WM):
    g = G.get(rid); race = byid.get(rid); v = EX.get(rid)
    if g is None or race is None or v is None or "3連単" not in race["pay"] or len(race["pay"]["3連単"]) > 1 or len(race["pay"].get("3連複", [])) > 1:
        return None
    nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or set(g["no"]) - set(nos):
        return None
    pos = {no: i for i, no in enumerate(nos)}
    sa, sm = prod.strengths(g, W3, WM); s_ai, s_mk = np.full(n, 1e-6), np.full(n, 1e-6)
    for i, no in enumerate(g["no"]):
        s_ai[pos[no]], s_mk[pos[no]] = sa[i], sm[i]
    P, Cc, M = X.perms(n)
    w3 = [pos[int(x)] for x in race["pay"]["3連単"][0]["combo"].split("-")]
    wf = int(np.where((Cc == sorted(w3)).all(1))[0][0])
    return dict(n=n, tri=tri, trio=trio, s_ai=s_ai, s_mk=s_mk, wf=wf, pay_f=race["pay"]["3連複"][0]["yen"],
                debut=float((g["debut"] == 1).mean()))

def fit_bw(rids, W3, WM):
    dd = []
    for rid in rids:
        a = arrays(rid, W3, WM)
        if not a: continue
        n = a["n"]; pt, pmt = X.pl_tri(a["s_ai"]), X.pl_tri(a["s_mk"])
        q, ok = X.market_prob(a["trio"])
        if ok[a["wf"]]:
            dd.append((np.stack([np.log(q + 1e-9), np.log(X.trio_from_tri(pt, n) + 1e-12), np.log(X.trio_from_tri(pmt, n) + 1e-12)], 1).astype(np.float32), ok, a["wf"]))
    def nll(w):
        L = 0; Gr = np.zeros(3)
        for Xm, ok, wi in dd:
            s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
            L += s[wi] - mx - np.log(Zs); Gr += Xm[wi] - (p[:, None] * Xm).sum(0)
        return -L, -Gr
    return minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B").x.tolist()

rng = np.random.default_rng(0); exr = set(EX)
bets, rraces = [], []
cache = None
for name, a0, a1, b0, b1 in FOLDS:
    t0 = time.time()
    if name == "F8":
        W3, WM, bw = cache
    else:
        tr = df[(df.date >= a0) & (df.date <= a1)]
        W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3); WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
        trr = [r for r in tr.rid.unique() if r in exr]; samp = rng.choice(trr, min(6000, len(trr)), replace=False)
        bw = fit_bw(samp, W3, WM); cache = (W3, WM, bw)
    BW = {"f": bw, "t": bw}
    te = df[(df.date >= b0) & (df.date <= b1)]
    for rid in te.rid.unique():
        race = byid[rid]
        a = arrays(rid, W3, WM)
        base = dict(fold=name, rid=rid, date=race["date"], venue=race.get("venue"), surface=race.get("surface"),
                    distance=int(race.get("distance") or 0), n=int(race.get("n") or 0), cls=race.get("cls") or race.get("name"))
        if not a:
            rraces.append(dict(base, status="データ不足")); continue
        pr, _ = prod.exotic_probs(a["s_ai"], a["s_mk"], a["tri"], a["trio"], BW)
        pf, okf = pr["f"]
        if pf is None:
            rraces.append(dict(base, status="データ不足")); continue
        o = a["trio"]; ev = pf * o
        c1 = okf & (ev >= 1); c2 = c1 & (pf >= 0.01); c3 = c2 & (o >= 10)
        st = "買い" if c3.any() else ("期待値1以上なし" if not c1.any() else ("確率1%未満のみ" if not c2.any() else "オッズ10倍未満のみ"))
        mx = float(ev[okf].max()) if okf.any() else np.nan
        lp = float(np.log(pf[a["wf"]] + 1e-12) - np.log(X.market_prob(o)[0][a["wf"]] + 1e-12)) if okf[a["wf"]] else np.nan
        rraces.append(dict(base, status=st, maxev=mx, debut=a["debut"], win_lift=lp, pay_f=a["pay_f"]))
        for i in np.where(c3)[0]:
            bets.append(dict(base, odds=float(o[i]), p=float(pf[i]), ev=float(ev[i]), ret=a["pay_f"] if i == a["wf"] else 0))
    print(name, b0, b1, "bw", np.round(bw, 3).tolist(), "races", te.rid.nunique(), "bets", sum(1 for b in bets if b["fold"] == name), f"{time.time()-t0:.0f}s", flush=True)
    pd.DataFrame(bets).to_pickle("/tmp/audit/bets.pkl"); pd.DataFrame(rraces).to_pickle("/tmp/audit/races.pkl")
print("done")
