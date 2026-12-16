"""最適化の安定性（第2回指示書 第9条）。ライブラリの成功フラグだけでなく、終了理由・関数値・勾配・係数と、初期値を変えたときの一致を確かめる。
実データの1期間（F7 の学習期間 2022-03-01〜2025-05-31）で、勝ち馬モデル・着順別モデル・人気だけの3つを、初期値を変えて解き直す。
合格の条件：すべて収束、1レースあたりの勾配の最大が 1e-6 未満、初期値を変えたときの関数値の差が相対 1e-9 未満、係数の差が 1e-4 未満。
使い方：python3 research/tests/test_fit_stability.py  → /tmp/research/fit_stability.json"""
import sys, json, pathlib, time
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "research"))
import pl, stage, prod, feats  # noqa: E402

t0 = time.time(); df = feats.cached(None, "", feats.CUT); tr = df[(df.date >= "20220301") & (df.date <= "20250531")]
COLS = ["logp_mkt"] + prod.Z; P = pl.pack(tr, COLS); PM = pl.pack(tr, ["logp_mkt"]); K = len(COLS); rng = np.random.default_rng(9)
res = {"学習レース": len(P["X"]), "同着のあるレース": len(P["T"]), "止める条件": pl.OPT, "models": {}}


def runs(label, fn, inits):
    pl.FITS.clear(); xs = []
    for x0 in inits: xs.append(np.asarray(fn(x0), float).ravel())
    recs = list(pl.FITS); f = np.array([r["fun"] for r in recs])
    d = {"初期値の数": len(inits), "終了理由": sorted({r["message"] for r in recs}), "収束": all(r["success"] for r in recs), "反復回数": [r["nit"] for r in recs],
         "関数値": [round(v, 6) for v in f], "関数値の差（相対）": float((f.max() - f.min()) / abs(f.mean())), "勾配の最大（1レースあたり）": max(r["grad_max_per_race"] for r in recs),
         "勾配の最大": max(r["grad_max"] for r in recs), "係数の差の最大": float(max(np.abs(x - xs[0]).max() for x in xs)), "係数の絶対値の最大": float(np.abs(xs[0]).max())}
    res["models"][label] = d; return d


flat = lambda st: np.r_[st["w"], np.ravel(st["D"])]
a = runs("勝ち馬モデル（pl.fit）", lambda x0: pl.fit(P, l2=3, stages=3, x0=x0), [None] + [rng.normal(0, 0.3, K) for _ in range(3)])
b = runs("着順別モデル（stage.fit）", lambda x0: flat(stage.fit(P, x0=x0)), [None] + [rng.normal(0, 0.1, 3 * K) for _ in range(2)])
c = runs("人気だけ（stage.fit_market）", lambda x0: stage.fit_market(PM, x0=x0), [None, [0.5, 0.5, 0.5], [1.5, 1.0, 0.5]])
json.dump(res, open("/tmp/research/fit_stability.json", "w"), ensure_ascii=False, indent=1)
for k, d in res["models"].items():
    print(k, json.dumps(d, ensure_ascii=False))
    assert d["収束"] and d["勾配の最大（1レースあたり）"] < 1e-6 and d["関数値の差（相対）"] < 1e-9 and d["係数の差の最大"] < 1e-4, (k, d)
print(f"合格：3つのモデルとも、初期値を変えても同じ解（{time.time()-t0:.0f}秒）")
