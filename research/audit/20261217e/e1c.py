# 監査役の追加計算：E1（3連単オッズそのもの）に係数を1つだけ当てはめた版（p ∝ q^a。人気と穴の偏りの補正）。学習期間で a を決め、採点期間で対数損失。
# E1 は係数なし、D・E2・G は係数あり、という非対称がどの程度効くかを見る。自分のコードだけ。
import sys, pickle, base64, itertools, array, numpy as np, pandas as pd
from scipy.optimize import minimize_scalar
FOLD = sys.argv[1]; fp = sys.argv[2]
FOLDS = {"F1": ("20170301", "20190531", "20190601", "20200531"), "F7": ("20220301", "20250531", "20250601", "20260531")}
a0, a1, b0, b1 = FOLDS[FOLD]
df = pd.read_pickle(fp)[["rid", "date", "no", "pos"]]; df = df[(df.date >= a0) & (df.date <= b1)]
EX = pickle.load(open("/tmp/ten/ex.pkl", "rb")); own = pd.read_pickle(f"/tmp/audit9/mb_own_{FOLD}.pkl"); test_rids = set(own.index)
def u4(s): a = array.array("I"); a.frombytes(base64.b64decode(s)); return np.array(a, float)
PC = {}
def perms(n):
    if n not in PC: PC[n] = np.array(list(itertools.permutations(range(n), 3)))
    return PC[n]
tr, te = [], {}
for rid, g in df.groupby("rid", sort=False):
    v = EX.get(rid); d = g.date.iloc[0]
    if not v or (d > a1 and rid not in test_rids) or (g.pos <= 3).sum() < 3: continue
    en = list(v["nos"]); ne = len(en); tri = u4(v["tri"]) / 10; nos = [int(x) for x in g.no]
    if len(tri) != ne * (ne - 1) * (ne - 2) or not set(nos) <= set(en) or not (tri > 0).any(): continue
    PE = perms(ne); present = np.array([x in set(nos) for x in en]); ok = (tri > 0) & present[PE].all(1)
    lq = np.where(ok, -np.log(np.where(ok, tri, 1)), -np.inf)
    pos = dict(zip(nos, g.pos.to_numpy(float))); grp = [[x for x in nos if pos[x] == k] for k in (1, 2, 3)]; grp = [x for x in grp if x]
    seqs = {tuple(itertools.chain.from_iterable(c))[:3] for c in itertools.product(*[itertools.permutations(x) for x in grp])}
    idx = [int(np.where((PE == [en.index(x) for x in s]).all(1))[0][0]) for s in seqs]
    if not all(ok[i] for i in idx): continue   # 当たりの並びにオッズが無いレースは a の当てはめから外す（採点では下で数える）
    (tr if d <= a1 else te.setdefault("x", [])).append((rid, lq.astype(np.float64), idx))
te = te["x"]; print(FOLD, "学習", len(tr), "採点", len(te), "（採点は独立計算の共通レースのうち当たりの並びにオッズがあるもの）", len(test_rids))
def nll(a, items):
    out = []
    for rid, lq, idx in items:
        s = a * lq; m = s[np.isfinite(s)].max(); Z = np.exp(s[np.isfinite(s)] - m).sum(); out.append(-(np.log(np.exp(s[idx] - m).sum()) - np.log(Z)))
    return np.array(out)
r = minimize_scalar(lambda a: nll(a, tr).sum(), bounds=(0.5, 1.5), method="bounded", options={"xatol": 1e-5}); a = r.x
e1 = pd.Series(nll(1.0, te), index=[x[0] for x in te]); e1c = pd.Series(nll(a, te), index=e1.index)
print("当てはめた係数 a", round(a, 4), "| 採点：E1（a=1）", round(e1.mean(), 5), "E1c（a 当てはめ）", round(e1c.mean(), 5), "差", round((e1c - e1).mean(), 5))
o = own.loc[e1.index]; print("同じレースでの独立計算の値：", {m: round(float(o[m].mean()), 5) for m in ("B", "D", "E2", "G_B", "G_E", "E1")})
def ci(x, n=3000):
    g = pd.DataFrame({"date": o.date.values, "d": x.values}).groupby("date").d.agg(["sum", "size"]); rng = np.random.default_rng(4); s, c = g["sum"].values, g["size"].values
    b = [s[i].sum() / c[i].sum() for i in (rng.integers(0, len(g), len(g)) for _ in range(n))]; return [round(float(x.mean()), 5)] + np.percentile(b, [2.5, 97.5]).round(5).tolist()
for m in ("D", "E2", "G_B", "G_E"): print(f"{m} − E1c", ci(o[m] - e1c))
