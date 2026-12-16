"""監査役の切り分け用ドライバ：現在のコードを import し、指定した修正だけを修正前の動きに戻して walkforward（と tri_points）を実行する。
追跡されているファイルは変更しない（メモリ上の差し替えだけ）。出力は /tmp/research に出るので、終わったら OUT に移す。
使い方: python3 ablate.py OUT [oldpack] [oldcls] [asofoff] [tight] [seed=N] [revtie] [tri] [nowf]"""
import sys, os, shutil, importlib.util, json, pathlib, numpy as np
OUT = pathlib.Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True); flags = set(sys.argv[2:])
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import features as F, pl, feats
def old(name, path):
    sp = importlib.util.spec_from_file_location(name, path); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
if "oldpack" in flags:
    pl.pack = old("pl_old", "/tmp/audit4/before/model/pl.py").pack
if "revtie" in flags:      # 同着の並び順を逆にする：各レースの行を馬番の降順にしてから詰める（同着以外の結果には影響しないはず）
    _p = pl.pack
    def pack_rev(df, cols, order_col="pos"):
        return _p(df.sort_values(["date", "rid", "no"], ascending=[True, True, False]) if "no" in df.columns else df, cols, order_col)
    pl.pack = pack_rev
if "oldcls" in flags:
    F.class_level = old("features_old", "/tmp/audit4/before/model/features.py").class_level
if "asofoff" in flags:
    feats.ASOF = False
if "oldcls" in flags or "asofoff" in flags:
    feats.CACHE = pathlib.Path("/tmp/audit4/cache_" + "_".join(sorted(f for f in flags if f in ("oldcls", "asofoff")))); feats.CACHE.mkdir(exist_ok=True)
if "tight" in flags:
    import scipy.optimize as so; _m = so.minimize
    def tight(fun, x0, *a, **k):
        if k.get("method") == "L-BFGS-B": k["options"] = {"ftol": 1e-15, "gtol": 1e-9, "maxiter": 5000, "maxfun": 100000, "maxls": 50}
        elif k.get("method") == "Nelder-Mead": k["options"] = {"xatol": 1e-10, "fatol": 1e-12, "maxiter": 20000}
        return _m(fun, x0, *a, **k)
    so.minimize = tight; pl.minimize = tight
import walkforward as wf
for f in flags:
    if f.startswith("seed="): wf.SEED = int(f[5:])
if "tight" in flags:
    wf.minimize = tight
if "nowf" not in flags:
    wf.run()
    for f in ("wf_bets.pkl", "wf_races.pkl", "wf_fits.json", "wf_meta.json"): shutil.move("/tmp/research/" + f, OUT / f)
if "tri" in flags:
    import tri_points as tp, stage
    pl.FITS.clear()
    if "tight" in flags: tp.minimize = tight; stage.minimize = tight
    for f in flags:
        if f.startswith("seed="): tp.SEED = int(f[5:])
    tp.run()
    for f in ("tri_points_bets.pkl", "tri_points_meta.json", "tri_fits.json"): shutil.move("/tmp/research/" + f, OUT / f)
print("完了", OUT, sorted(flags))
