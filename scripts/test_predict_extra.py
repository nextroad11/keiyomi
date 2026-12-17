"""予想（model/predict.py）を実際に動かす再発防止テスト（独立監査 第6回の t01 を取り込んだ）。学習済みの部品の代わりに合成のモデルと特徴量。中身は架空。
確かめること：(1) 3連系の追加の時点（15分前）があっても無くても、予想の出力は同じ（設定あり＝設定なし）。(2)「前日」だけのレースにも3連系の買い目が出る。
(3) 締切前の3連系が無く結果のあるレースに、確定オッズでの参考の買い目（ref）が出る。--redo-ref でも同じ。
使い方：python3 scripts/test_predict_extra.py"""
import os, sys, json, subprocess, shutil, pickle, pathlib, itertools, tempfile
import numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parent.parent; W = pathlib.Path(tempfile.mkdtemp(prefix="predict_test_"))
os.environ.update(APP_PASS="test-only-not-real", KEIYOMI_DEV="0"); os.environ.pop("NTFY_TOPIC", None)
sys.path[:0] = [str(ROOT / "scraper"), str(ROOT / "model")]
from store import Store; import odds_codec, features as F
DATE = "20261219"; VER = "synthetic v1"
rng = np.random.default_rng(7)
def mk_rows(rids, n=8):
    rng = np.random.default_rng(7)
    rows = []
    for rid in rids:
        for no in range(1, n + 1):
            d = {"rid": rid, "date": DATE, "no": no, "odds": float(no * 2.5), "body": np.nan, "body_diff": 0.0, "runs": int(rng.integers(0, 20)), "sex": "牡" if no % 2 else "牝", "pos": np.nan}
            for c in F.FEATURES:
                if c not in d: d[c] = float(rng.normal())
            d["debut"] = 0.0; d["body_diff"] = 0.0
            rows.append(d)
    return pd.DataFrame(rows)
def odds_tables(nos, seed):
    r = np.random.default_rng(seed)
    tri = {p: round(float(r.uniform(20, 3000)), 1) for p in itertools.permutations(nos, 3)}
    trio = {c: round(float(r.uniform(5, 800)), 1) for c in itertools.combinations(nos, 3)}
    return trio, tri
def ex_snap(nos, seed, at, mins):
    trio, tri = odds_tables(nos, seed)
    return {"at": at, "mins": mins, "nos": nos, "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True)}
def tf_snap(nos, at, mins, k=1.0):
    return {"at": at, "mins": mins, "odds": {str(no): {"win": round(no * 2.5 * k, 1), "pmin": 1.1} for no in nos}}
def card(nos):
    return {"name": "テスト", "surface": "芝", "distance": 1600, "runners": [{"no": no, "waku": (no + 1) // 2, "name": f"馬{no}", "jockey": "騎手"} for no in nos]}
nos = list(range(1, 9))
# 場面：rid -> (tf, ex)。ex の鍵の組み合わせで変わり方を見る
R = {
 f"{DATE}-05-01": dict(post="10:00", tf={"前日": tf_snap(nos, "2026-12-18T21:00:00+09:00", 780.0)}, ex={"前日": ex_snap(nos, 1, "2026-12-18T21:00:00+09:00", 780.0)}),
 f"{DATE}-05-02": dict(post="10:30", tf={"前日": tf_snap(nos, "2026-12-18T21:00:00+09:00", 810.0), "30": tf_snap(nos, "2026-12-19T10:00:00+09:00", 30.0, 1.1), "10": tf_snap(nos, "2026-12-19T10:20:00+09:00", 10.0, 1.2)},
                    ex={"前日": ex_snap(nos, 2, "2026-12-18T21:00:00+09:00", 810.0), "30": ex_snap(nos, 3, "2026-12-19T10:00:00+09:00", 30.0), "10": ex_snap(nos, 4, "2026-12-19T10:20:00+09:00", 10.0)}),
 f"{DATE}-05-03": dict(post="11:00", tf={"30": tf_snap(nos, "2026-12-19T10:30:00+09:00", 30.0), "15": tf_snap(nos, "2026-12-19T10:45:00+09:00", 15.0)},
                    ex={"30": ex_snap(nos, 5, "2026-12-19T10:30:00+09:00", 30.0), "15": ex_snap(nos, 6, "2026-12-19T10:45:10+09:00", 14.8)}),
 # 結果あり・締切前の3連系が無い（取り損ね）→ 確定オッズで参考の買い目（ref）
 f"{DATE}-05-04": dict(post="09:30", tf={"30": tf_snap(nos, "2026-12-19T09:00:00+09:00", 30.0)}, ex={}, result=True),
 # 結果あり・前日だけ
 f"{DATE}-05-05": dict(post="09:40", tf={"前日": tf_snap(nos, "2026-12-18T21:00:00+09:00", 760.0)}, ex={"前日": ex_snap(nos, 7, "2026-12-18T21:00:00+09:00", 760.0)}, result=True),
}
def build(root, keys_drop=()):
    D = Store(root / "data"); O = Store(root / "odds")
    W3 = [1.0] + [0.05] * len(F.FEATURES)
    D.write("model.json", {"version": VER, "W3": W3, "WM": [1.0], "BW": {"t": [0.6, 0.3, 0.1], "f": [0.6, 0.3, 0.1]}, "fig_end": "20261201"})
    live = {"date": DATE, "races": {}}; exl = {"races": {}}; res = {"races": {}}; exf = {"races": {}}
    for rid, s in R.items():
        live["races"][rid] = {"date": DATE, "post": s["post"], "venue": "中山", "rno": int(rid[-2:]), "jcd": "05", "card": card(nos), "tf": dict(s["tf"]), "ex": [], "result": bool(s.get("result"))}
        e = {k: v for k, v in s["ex"].items() if k not in keys_drop}
        if e: exl["races"][rid] = e
        if s.get("result"):
            trio, tri = odds_tables(nos, 99)
            res["races"][rid] = {"pay": {"3連複": [{"combo": "1-2-3", "yen": 1500}], "3連単": [{"combo": "1-2-3", "yen": 9000}]}, "runners": [{"no": i, "pos": i} for i in nos],
                                 "odds_final": {str(no): {"win": no * 2.4} for no in nos}}
            exf["races"][rid] = {"nos": nos, "trio": odds_codec.pack(nos, trio, False), "tri": odds_codec.pack(nos, tri, True), "n_trio": len(trio)}
    D.write(f"live/{DATE}.json", live); O.write(f"live/{DATE}.json", exl, gz=True)
    D.write(f"results/{DATE}.json", res); O.write(f"exotic/{DATE}.json", exf, gz=True)
    (root / "cache").mkdir(exist_ok=True)
    (root / "cache" / f"keiyomi_feat_{DATE}_{VER.replace(' ', '_').replace(':', '')}.pkl").write_bytes(pickle.dumps(mk_rows(list(R))))
def run(ver, root, extra=()):
    env = dict(os.environ, KEIYOMI_SAVE_NOW=str(root / "save_now"))
    p = subprocess.run([sys.executable, str(ROOT / "model/predict.py"), "--data", str(root / "data"), "--odds", str(root / "odds"), "--date", DATE, "--cache", str(root / "cache"), *extra],
                       capture_output=True, text=True, env=env, cwd=str(root), timeout=300)
    return p.returncode, p.stdout + p.stderr
def dump(root):
    S = Store(root / "data"); out = {}
    for f in sorted((root / "data/enc").rglob("*.json")):
        rel = str(f.relative_to(root / "data/enc"))
        if rel.startswith(("snap/",)):
            out[rel] = "(exists)"; continue
        out[rel] = S.read(rel)
    return out

def pred(root): return dump(root).get(f"pred/{DATE}.json", {}).get("races", {})


out = []
for extra in ((), ("--redo-ref",)):
    r1 = W / ("with15" + "".join(extra)); r1.mkdir(); build(r1); rc1, log1 = run("x", r1, extra)
    r2 = W / ("no15" + "".join(extra)); r2.mkdir(); build(r2, keys_drop=("15",)); rc2, log2 = run("x", r2, extra)
    assert rc1 == 0 and rc2 == 0, (log1[-500:], log2[-500:])
    a, b = pred(r1), pred(r2)
    diff = {rid: sorted(k for k in set(a.get(rid, {})) | set(b.get(rid, {})) if json.dumps(a.get(rid, {}).get(k), sort_keys=True) != json.dumps(b.get(rid, {}).get(k), sort_keys=True)) for rid in R}
    assert not any(diff.values()), diff
    p5 = a[f"{DATE}-05-01"]; assert p5.get("trio") or p5.get("tri"), ("前日だけのレースに3連系の買い目が無い", sorted(p5))
    p4 = a[f"{DATE}-05-04"]; assert p4.get("ref"), ("確定オッズでの参考の買い目が無い", sorted(p4))
    out.append(f"{'--redo-ref ' if extra else ''}15分前あり＝なし（{len(R)}レース全項目）、前日だけのレースに3連系の買い目あり、参考の買い目あり")
import predict
assert predict.legacy_ex({"前日": 1, "確定": 2, "30": 3, "15": 4, "20": 5}) == {"前日": 1, "確定": 2, "30": 3}
print("\n".join("合格 " + x for x in out)); print("合格 legacy_ex は追加の時点（15・20分前）だけを外す"); print("結果：全項目合格")
