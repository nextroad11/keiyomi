"""フォーメーションの「作り方」を工夫したらどうなるか（年ごとの時系列検証、ペーパーのみ）。
前回（tri_wide.py）は AI の順位どおりに機械的に並べた形だけだった。ここでは
 ①買うレースを選ぶ（その形の期待値の平均が基準以上のときだけ買う）
 ②馬の選び方を変える（割に合う並びによく出てくる馬で組む／過大評価の一番人気を外す）
を試す。学習の作り方は tri_points.py と同じ。100円均等・確定オッズ。"""
import sys, json, time, itertools, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import pl, exotic as X, stage, feats  # noqa: E402
from walkforward import FOLDS, SEED, load
from tri_points import arrays, fit_t2, COLS, boot
from tri_wide import idx_of


def form(r):  # 1着2頭 × 2着4頭 × 3着6頭（24点）
    return [(a, b, c) for a in r[:2] for b in r[:4] for c in r[:6] if len({a, b, c}) == 3]


def box4(r):
    return list(itertools.permutations(r[:4], 3))


def nagashi(r):  # 1着1頭 → 相手5頭（20点）
    return [(r[0], a, b) for a, b in itertools.permutations(r[1:6], 2)]


def run():
    races, EX = load(); byid = {r["id"]: r for r in races}; rng = np.random.default_rng(SEED); bets = []; NR = 0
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
            NR += 1
            p = X.blend([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], bw, ok); ev = np.where(ok, p * o, 0); d = byid[rid]["date"]
            win_ai = np.bincount(P[:, 0], weights=p, minlength=n); wm = np.exp(a["lm"]); wm = wm / wm.sum()
            r_ai = list(np.argsort(-win_ai)); fav = int(np.argmax(wm))
            good = ok & (ev >= 1.0) & (p >= 0.001); gp = np.where(good, p, 0)
            v1 = np.bincount(P[:, 0], weights=gp, minlength=n)                       # 割に合う並びの「1着」に出てくる重み
            va = v1 + np.bincount(P[:, 1], weights=gp, minlength=n) + np.bincount(P[:, 2], weights=gp, minlength=n)
            r_v1 = list(np.argsort(-(v1 + 1e-9 * win_ai))); r_va = list(np.argsort(-(va + 1e-9 * win_ai)))
            r_val = r_v1[:2] + [h for h in r_va if h not in r_v1[:2]]               # 1着は v1 の上位2頭、相手は va の順
            r_nofav = [h for h in r_ai if h != fav]
            cand = {"AIの順位でフォーメーション24点": form(r_ai), "割に合う馬でフォーメーション24点": form(r_val), "割に合う馬で4頭ボックス24点": box4(r_va),
                    "割に合う馬を1着に流し20点": nagashi([r_v1[0]] + [h for h in r_va if h != r_v1[0]]), "一番人気を外したフォーメーション24点": form(r_nofav)}
            for cn, cs in cand.items():
                idx = idx_of(P, n, cs); idx = idx[ok[idx]]
                if len(idx) < 6: continue
                m = float(ev[idx].mean()); hit = a["pay"] if a["wt"] in idx else 0
                over = win_ai[fav] < wm[fav] * 0.9   # AI が一番人気を人気より1割以上低く見ている
                bets.append((cn, name, rid, d, len(idx), m, hit, bool(over)))
        print(name, f"{time.time()-t0:.0f}秒", flush=True)
    B = pd.DataFrame(bets, columns=["c", "fold", "rid", "date", "pts", "mev", "ret", "over"]); B.attrs["N"] = NR
    B.to_pickle("/tmp/research/tri_form.pkl"); json.dump({"N": NR}, open("/tmp/research/tri_form_n.json", "w"))


def bt(b, n=2000):
    d = b.groupby("date").agg(c=("pts", "sum"), r=("ret", "sum")); rng = np.random.default_rng(SEED); c, r = d.c.values * 100, d.r.values
    return np.percentile([r[i].sum() / c[i].sum() for i in (rng.integers(0, len(d), len(d)) for _ in range(n))], [2.5, 97.5])


def summary():
    B = pd.read_pickle("/tmp/research/tri_form.pkl"); N = json.load(open("/tmp/research/tri_form_n.json"))["N"]; rows = []
    def add(label, b):
        if len(b) < 30: return
        lo, hi = bt(b); fr = b.groupby("fold").apply(lambda x: x.ret.sum() / x.pts.sum() / 100)
        rows.append(dict(買い方=label, 買うレース=f"{len(b)/N:.1%}", 平均点数=round(b.pts.mean(), 1), 的中率=f"{(b.ret>0).mean():.1%}", 当たりの平均配当=int(b.ret[b.ret > 0].mean()),
                         回収率=round(b.ret.sum() / b.pts.sum() / 100, 3), 下限=round(lo, 3), 上限=round(hi, 3), 百超え=f"{int((fr>1).sum())}/{len(fr)}"))
    for cn, b in B.groupby("c", sort=False):
        add(cn + "｜全レース", b)
        for th in (0.9, 1.0, 1.1):
            add(cn + f"｜形の期待値の平均が{th}以上のレースだけ", b[b.mev >= th])
        if "一番人気を外した" in cn:
            add(cn + "｜AIが一番人気を低く見るレースだけ", b[b.over]); add(cn + "｜同上＋期待値の平均0.9以上", b[b.over & (b.mev >= 0.9)])
    R = pd.DataFrame(rows); pd.set_option("display.width", 300); pd.set_option("display.max_rows", 99); print("対象", N); print(R.to_string(index=False))
    json.dump(rows, open("/tmp/research/tri_form_summary.json", "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    summary() if sys.argv[1:] == ["summary"] else run()
