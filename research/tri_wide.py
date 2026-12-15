"""3連単を6〜36点で買う買い方の勉強（年ごとの時系列検証、ペーパーのみ）。
①300倍以上になったレースの特徴 ②6〜36点の買い方（ボックス・流し・フォーメーション・期待値順）の的中率と回収率。
学習の作り方は tri_points.py と同じ。100円均等・確定オッズ。"""
import sys, json, time, itertools, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, stage, feats  # noqa: E402
from walkforward import FOLDS, SEED, load
from tri_points import arrays, fit_t2, COLS, boot


def idx_of(P, n, combos):
    key = P[:, 0] * n * n + P[:, 1] * n + P[:, 2]; want = np.array([a * n * n + b * n + c for a, b, c in combos])
    return np.where(np.isin(key, want))[0]


def shapes(r, n):
    """r: 強い順の馬の並び（AI または 人気）。名前 → 並びの一覧"""
    perm = itertools.permutations; out = {}
    out["上位3頭ボックス(6点)"] = list(perm(r[:3], 3))
    out["上位4頭ボックス(24点)"] = list(perm(r[:4], 3))
    out["1位を1着固定→2〜4位(6点)"] = [(r[0], a, b) for a, b in perm(r[1:4], 2)]
    out["1位を1着固定→2〜5位(12点)"] = [(r[0], a, b) for a, b in perm(r[1:5], 2)]
    out["1位を1着固定→2〜7位(30点)"] = [(r[0], a, b) for a, b in perm(r[1:7], 2)]
    out["1・2位→1〜4位→1〜6位(24点)"] = [(a, b, c) for a in r[:2] for b in r[:4] for c in r[:6] if len({a, b, c}) == 3]
    out["1位軸マルチ 相手2〜5位(36点)"] = [t for a, b in itertools.combinations(r[1:5], 2) for t in perm((r[0], a, b), 3)]
    return out


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}; rng = np.random.default_rng(SEED); bets, info = [], []
    for name, a0, a1, b0, b1 in FOLDS:
        t0 = time.time(); df = feats.cached(races, a1, b1); G = {rid: g for rid, g in df.groupby("rid", sort=False)}
        if name != "F8":
            tr = df[(df.date >= a0) & (df.date <= a1)]
            ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
            trr = sorted(r for r in tr.rid.unique() if r in EX); samp = rng.choice(trr, min(6000, len(trr)), replace=False)
            bw = fit_t2([a for a in (arrays(G.get(r), byid.get(r), EX.get(r)) for r in samp) if a], ST)
        te = df[(df.date >= b0) & (df.date <= b1)]
        for rid in te.rid.unique():
            a = arrays(G.get(rid), byid[rid], EX.get(rid))
            if not a or a["n"] < 8: continue
            n = a["n"]; P, _, _ = X.perms(n); o = a["tri"]
            st_t, st_m = stage.tri_probs(a["Xg"], a["lm"], ST); q, ok = X.market_prob(o)
            if ok.sum() == 0: continue
            p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); ev = p * o
            win_ai = np.bincount(P[:, 0], weights=p, minlength=n); r_ai = list(np.argsort(-win_ai)); r_mk = list(np.argsort(-a["lm"]))
            w = P[a["wt"]]; rk = {h: i + 1 for i, h in enumerate(r_mk)}; d = byid[rid]["date"]
            info.append(dict(fold=name, rid=rid, date=d, n=n, pay=a["pay"], pop1=rk[w[0]], pop2=rk[w[1]], pop3=rk[w[2]],
                             fav_win=float(np.exp(a["lm"]).max()), p_big=float(p[o >= 300].sum())))
            def add(vn, idx):
                for i in idx: bets.append((vn, name, rid, d, float(o[i]), a["pay"] if i == a["wt"] else 0))
            for src, r in (("AI", r_ai), ("人気", r_mk)):
                for sn, cs in shapes(r, n).items():
                    idx = idx_of(P, n, cs); add(f"{src}の{sn}", idx[ok[idx]])
            for cap in (6, 12, 24, 36):
                c = np.where(ok)[0]; add(f"確率の高い順{cap}点（期待値見ない）", c[np.argsort(-p[c])][:cap])
                for th in (1.0, 1.1, 1.25):
                    c = np.where(ok & (ev >= th) & (p >= 0.002))[0]
                    if len(c) >= 6: add(f"期待値{th}以上・確率0.2%以上を確率順に6〜{cap}点", c[np.argsort(-p[c])][:cap])
            # AIの上位4頭ボックスのうち期待値1以上だけ／人気より評価の高い馬（AI÷人気が最大、AI上位6頭内）を軸にマルチ
            idx = idx_of(P, n, shapes(r_ai, n)["上位4頭ボックス(24点)"]); add("AIの上位4頭ボックスのうち期待値1以上だけ", idx[ok[idx] & (ev[idx] >= 1)])
            wm = np.exp(a["lm"]); top6 = r_ai[:6]; ax = max(top6, key=lambda h: win_ai[h] / wm[h]); others = [h for h in r_ai if h != ax][:4]
            add("AIが人気より高く見る馬を軸にマルチ 相手4頭(36点)", idx_of(P, n, [t for x, y in itertools.combinations(others, 2) for t in itertools.permutations((ax, x, y), 3)]))
        print(name, f"{time.time()-t0:.0f}秒", flush=True)
    pd.DataFrame(bets, columns=["v", "fold", "rid", "date", "odds", "ret"]).to_pickle("/tmp/research/tri_wide_bets.pkl"); pd.DataFrame(info).to_pickle("/tmp/research/tri_wide_info.pkl")


def summary():
    B = pd.read_pickle("/tmp/research/tri_wide_bets.pkl"); I = pd.read_pickle("/tmp/research/tri_wide_info.pkl"); N = len(I); out = {}
    big = I[I.pay >= 30000]; print("対象", N, "レース（8頭以上）/ 300倍以上", f"{len(big)/N:.1%}")
    d = lambda x: dict(レース=len(x), 一番人気が1着=round((x.pop1 == 1).mean(), 3), 一番人気が3着内=round(((x.pop1 == 1) | (x.pop2 == 1) | (x.pop3 == 1)).mean(), 3),
                       勝ち馬が4番人気以下=round((x.pop1 >= 4).mean(), 3), 三頭とも5番人気以内=round((x[["pop1", "pop2", "pop3"]].max(1) <= 5).mean(), 3),
                       七番人気以下が3着内=round((x[["pop1", "pop2", "pop3"]].max(1) >= 7).mean(), 3), 平均頭数=round(x.n.mean(), 1))
    out["feat"] = {"300倍未満": d(I[I.pay < 30000]), "300倍以上": d(big)}; print(pd.DataFrame(out["feat"]).to_string())
    I["q"] = pd.qcut(I.p_big, 5, labels=False); t = I.groupby("q").apply(lambda x: pd.Series(dict(予想=x.p_big.mean(), 実際=(x.pay >= 30000).mean(), 頭数=x.n.mean(), 一番人気の人気=x.fav_win.mean()))).round(3)
    print("AIが見た『300倍以上になる確率』で5つに分けた結果"); print(t.to_string()); out["pbig"] = t.reset_index().to_dict("records")
    rows = []
    for vn, b in B.groupby("v", sort=False):
        rr = b.groupby("rid").ret.sum(); lo, hi = boot(b); fr = b.groupby("fold").apply(lambda x: x.ret.sum() / len(x) / 100)
        rows.append(dict(買い方=vn, 買うレース=round(len(rr) / N, 3), 平均点数=round(len(b) / len(rr), 1), 的中率=round((rr > 0).mean(), 4), 当たりの平均配当=int(rr[rr > 0].mean()) if (rr > 0).any() else 0,
                         回収率=round(b.ret.sum() / len(b) / 100, 3), 下限=round(lo, 3), 上限=round(hi, 3), 百超え=f"{int((fr > 1).sum())}/8"))
    R = pd.DataFrame(rows); pd.set_option("display.width", 300); pd.set_option("display.max_rows", 99); print(R.to_string(index=False)); out["bets"] = rows
    # 荒れそうなレース（p_big 上位2割）だけに絞った場合
    hot = set(I[I.q == 4].rid); rows2 = []
    for vn, b in B[B.rid.isin(hot)].groupby("v", sort=False):
        rr = b.groupby("rid").ret.sum(); lo, hi = boot(b)
        rows2.append(dict(買い方=vn, 的中率=round((rr > 0).mean(), 4), 回収率=round(b.ret.sum() / len(b) / 100, 3), 下限=round(lo, 3), 上限=round(hi, 3)))
    print("荒れそうな2割のレースだけ"); print(pd.DataFrame(rows2).to_string(index=False)); out["hot"] = rows2
    json.dump(out, open("/tmp/research/tri_wide_summary.json", "w"), ensure_ascii=False, indent=1, default=float)


if __name__ == "__main__":
    summary() if sys.argv[1:] == ["summary"] else run()
