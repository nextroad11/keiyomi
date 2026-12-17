# 監査役の同着チェック（試験用データ）。参照計算は自前：全 n(n-1)(n-2) 通りの3連単の確率を作り、
# 「JRAの規程で当たりになる3連単の組」を着順から自前で列挙して足す。pl/stage は検査される側としてだけ呼ぶ。
import sys, itertools, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model")
import pl, stage

def winning_trifectas(pos):
    """着順（同着あり）→当たりの3連単（行位置の並び）の集合。定義から直接：
    並び (i,j,k) が当たり ⇔ ある「同着を任意に解いた全順序」で i,j,k が上位3頭になる。"""
    n = len(pos); fin = [i for i in range(n) if np.isfinite(pos[i])]
    out = set()
    # 同着を解いた全順序を全部作る（着順の値で整列し、同値の中の順列を全部）
    vals = sorted({pos[i] for i in fin})
    groups = [[i for i in fin if pos[i] == v] for v in vals]
    # 上位3頭に関係する組だけ（累積が3を超えたら打ち切り）
    use = []; c = 0
    for g in groups:
        use.append(g); c += len(g)
        if c >= 3: break
    for combo in itertools.product(*[itertools.permutations(g) for g in use]):
        seq = tuple(itertools.chain.from_iterable(combo))[:3]
        out.add(seq)
    return out

def tri_prob(S, q):
    n = len(S[0]); alive = np.ones(n, bool); p = 1.0
    for k, i in enumerate(q):
        e = np.exp(S[k] - S[k][alive].max()); p *= e[i] / e[alive].sum(); alive[i] = False
    return p

def ref_nll(df, cols, scorefn):
    tot = 0.0
    for _, g in df.groupby("rid", sort=False):
        X = g[cols].to_numpy(float); S = scorefn(X); pos = g.pos.to_numpy(float)
        W = winning_trifectas(pos)
        W = {q for q in W if all(pos[i] <= 3 for i in q)}   # 開発者の定義：着順3以内だけ（入線が3頭未満なら短い並び）
        if not W: continue
        tot += np.log(sum(tri_prob(S, q) for q in W))
    return -tot

rng = np.random.default_rng(5)
def mk(cases, n=8):
    rows = []
    for r, c in enumerate(cases):
        x = rng.normal(size=(n, 3)); pos = np.array(list(c) + list(range(len(c) + 1, n + 1)), float)[:n]
        pos[len(c):] = np.arange(len(c) + 1, n + 1)
        perm = rng.permutation(n)
        for i in perm: rows.append(dict(rid=f"r{r:03d}", pos=pos[i], a=x[i, 0], b=x[i, 1], c=x[i, 2]))
    return pd.DataFrame(rows)

CASES = {"同着なし": (1, 2, 3), "1着同着2頭": (1, 1, 3), "2着同着2頭": (1, 2, 2), "3着同着2頭": (1, 2, 3, 3), "1着同着3頭": (1, 1, 1),
         "1着同着4頭": (1, 1, 1, 1), "2着同着3頭": (1, 2, 2, 2), "3着同着3頭": (1, 2, 3, 3, 3), "1着同着+3着同着": (1, 1, 3, 3), "1着同着3頭の次": (1, 1, 1, 4)}
cols = ["a", "b", "c"]; w = np.array([0.4, -0.3, 0.2]); th = np.r_[w, rng.normal(size=6) * 0.3]
D = th[3:].reshape(2, 3)
print("ケース | 当たりの3連単の数(自前) | pl.orderingsの数 | PL尤度の差 | 着順別尤度の差")
for name, c in CASES.items():
    df = mk([c] * 6); P = pl.pack(df, cols)
    g0 = df[df.rid == "r000"]; mine = winning_trifectas(g0.pos.to_numpy(float)); theirs = set(pl.orderings(g0.pos.to_numpy(float)))
    d1 = abs(pl._loglik(w, P, 0.0, 3)[0] - ref_nll(df, cols, lambda X: [X @ w] * 3))
    d2 = abs(stage._ll(th, P, 3, 0.0, 0.0)[0] - ref_nll(df, cols, lambda X: [X @ w, X @ (w + D[0]), X @ (w + D[1])]))
    # 3着同着どうしを含む組が当たりに入っていないか
    pos = g0.pos.to_numpy(float); third = [i for i in range(len(pos)) if pos[i] == 3]
    both = [q for q in theirs if len(third) >= 2 and sum(i in third for i in q) >= 2 and (pos == 1).sum() + (pos == 2).sum() >= 2]
    print(f"{name} | {len(mine)} | {len(theirs)} | {d1:.1e} | {d2:.1e} | 集合一致 {mine == theirs} | 3着同着どうしを含む組 {len(both)}")
    assert mine == theirs and d1 < 1e-9 and d2 < 1e-9 and not both
# 1着の対数損失（stages=1）：1着同着なら2頭の確率の和
df = mk([(1, 1, 3)] * 5 + [(1, 2, 3, 3)] * 5 + [(1, 2, 3)] * 5); P = pl.pack(df, cols)
ref = 0
for _, g in df.groupby("rid", sort=False):
    s = g[cols].to_numpy() @ w; p = np.exp(s) / np.exp(s).sum(); ref -= np.log(p[g.pos.to_numpy() == 1].sum())
print("1着（stages=1）の尤度の差", abs(pl._loglik(w, P, 0.0, 1)[0] - ref))
print("winner_logloss（O[:,0] を使う＝1着同着は並びの最初の1頭だけ）", pl.winner_logloss(pl.win_prob(w, P), P), "参照（和）", ref / 15)
# 勾配（数値微分）
allc = mk(list(CASES.values()) * 4); P = pl.pack(allc, cols)
ng = lambda f, x, h=1e-6: np.array([(f(x + h * e) - f(x - h * e)) / (2 * h) for e in np.eye(len(x))])
print("勾配の差 pl", np.abs(pl._loglik(w, P, 3.0, 3)[1] - ng(lambda v: pl._loglik(v, P, 3.0, 3)[0], w)).max(),
      "pl stages=1", np.abs(pl._loglik(w, P, 3.0, 1)[1] - ng(lambda v: pl._loglik(v, P, 3.0, 1)[0], w)).max(),
      "stage", np.abs(stage._ll(th, P, 3)[1] - ng(lambda v: stage._ll(v, P, 3)[0], th)).max())
# 入れ替え：行順を変えて学習
big = mk([CASES[k] for k in CASES] * 30)
# 着順をスコアに依存させる（係数が0でない学習）
rows = []
for r in range(300):
    n = 9; x = rng.normal(size=(n, 3)); pos = np.empty(n); pos[np.argsort(-(x @ np.array([0.8, -0.5, 0.3]) + rng.gumbel(size=n)))] = np.arange(1, n + 1.0)
    c = list(CASES.values())[r % len(CASES)]; srt = np.argsort(pos)
    for k, v in enumerate(c): pos[srt[k]] = v
    for i in range(n): rows.append(dict(rid=f"r{r:03d}", pos=pos[i], a=x[i, 0], b=x[i, 1], c=x[i, 2]))
df = pd.DataFrame(rows)
def shuf(df, seed):
    r = np.random.default_rng(seed); return pd.concat([g.iloc[r.permutation(len(g))] for _, g in df.groupby("rid", sort=False)]).reset_index(drop=True)
b = (pl.fit(pl.pack(df, cols), l2=3), stage.fit(pl.pack(df, cols)), stage.fit_market(pl.pack(df, ["a"])))
for s in (11, 12, 13):
    d = shuf(df, s); r_ = (pl.fit(pl.pack(d, cols), l2=3), stage.fit(pl.pack(d, cols)), stage.fit_market(pl.pack(d, ["a"])))
    print("入れ替え", s, "係数の差 pl", np.abs(r_[0] - b[0]).max(), "stage", max(np.abs(np.array(r_[1]["w"]) - b[1]["w"]).max(), np.abs(np.array(r_[1]["D"]) - b[1]["D"]).max()), "market", np.abs(np.array(r_[2]) - b[2]).max())
print("学習した係数", np.round(b[0], 3), np.round(b[2], 3))
