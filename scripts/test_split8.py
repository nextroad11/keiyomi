"""第8回 A（G1-C・G1-D）：取得と予測の分離（scripts/split8.py）の試験。偽のデータ・合成のモデル。JRA にはアクセスしない。合言葉は試験用。
G1-C：同じ入力（写し）・同じモデル・同じ乱数で、今の直列の予想（作業木の上で predict.py）と、分けた予想（写しの上で予想 → 公開 → 作業木へ写す）の
      出力（pred・virt・paper・snap）が一致すること。2回続けて（2回目は前の予想を引き継ぐ）。取得係の持ち物は変わらないこと。
G1-D：写しが公開の後に変わった・予想が持ち物の外に書いた・予想の出力が公開の後に変わった・持ち物の外のパスが出力に入った、
      で公開・写しを止めること（誤って正常にしない）。取得係の一時ファイルからの書き込みが写しを変えないこと。使用中の写しを消さないこと。
使い方：python3 scripts/test_split8.py"""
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



os.environ["KEIYOMI_DEV"] = "0"
import store as _store
SPL = [sys.executable, str(ROOT / "scripts/split8.py")]
def sp(*a, ok=True):
    p = subprocess.run(SPL + list(a), capture_output=True, text=True, timeout=120)
    if ok: assert p.returncode == 0, (a, p.stdout, p.stderr)
    return p.returncode, p.stdout + p.stderr
def own_dump(root):
    return {k: v for k, v in dump(root).items() if k.split("/")[0] in ("pred", "virt", "paper", "snap")}
def rest_dump(root):
    return {k: v for k, v in dump(root).items() if k.split("/")[0] not in ("pred", "virt", "paper", "snap")}
def split_once(root, r8, slot):
    sp("publish", "--root", str(r8), "--data", str(root / "data"), "--odds", str(root / "odds"), "--slot", slot)
    sid = (r8 / "snap" / "LATEST").read_text().strip(); w = r8 / "work"
    sp("prepare", "--root", str(r8), "--id", sid, "--work", str(w), "--data", str(root / "data"))
    (w / "cache").mkdir(exist_ok=True); shutil.copytree(root / "cache", w / "cache", dirs_exist_ok=True)
    rc, log = run("x", w); assert rc == 0, log[-800:]
    sp("finish", "--root", str(r8), "--id", sid, "--work", str(w))
    sp("collect", "--root", str(r8), "--data", str(root / "data"))
    return sid, w
ok = []
# --- G1-C：直列と分離の出力の一致（2回続けて） ---
A = W / "serial"; A.mkdir(); build(A); B = W / "split"; B.mkdir(); build(B); r8 = W / "r8"
rest0 = rest_dump(B)
for k in range(2):
    rc, log = run("x", A); assert rc == 0, log[-800:]
    split_once(B, r8, f"10{k:02d}")
    a, b = own_dump(A), own_dump(B)
    d = sorted(x for x in set(a) | set(b) if json.dumps(a.get(x), sort_keys=True, ensure_ascii=False) != json.dumps(b.get(x), sort_keys=True, ensure_ascii=False))
    assert not d, ("直列と分離で予想の出力が違う", k, d[:5])
assert rest_dump(B) == rest0, "取得係の持ち物が変わった"
assert a.get(f"pred/{DATE}.json", {}).get("races"), "予想が空（試験の作り方を見直す）"
ok.append(f"G1-C 直列と分離の予想の出力が一致（2回続けて。{len(a)} ファイル、取得係の持ち物は不変）")
# --- G1-D ---
C = W / "d"; C.mkdir(); build(C); r9 = W / "r9"
sp("publish", "--root", str(r9), "--data", str(C / "data"), "--odds", str(C / "odds"), "--slot", "1100")
sid = (r9 / "snap" / "LATEST").read_text().strip(); w = r9 / "work"
# 取得係の一時ファイルからの書き込み（Store.ATOMIC）は写しを変えない
_store.Store.ATOMIC = True; S = Store(C / "data"); lv = S.read(f"live/{DATE}.json"); lv["x_after_publish"] = 1; S.write(f"live/{DATE}.json", lv)
sp("prepare", "--root", str(r9), "--id", sid, "--work", str(w), "--data", str(C / "data"))
assert "x_after_publish" not in Store(w / "data").read(f"live/{DATE}.json"), "取得係の書き込みが写しに入った"
ok.append("G1-D 公開の後の取得係の書き込み（一時ファイルからの付け替え）は写しを変えない")
# 使用中の写しは片づけで消さない
for i in range(7): sp("publish", "--root", str(r9), "--data", str(C / "data"), "--odds", str(C / "odds"), "--slot", f"12{i:02d}")
assert (r9 / "snap" / sid).exists(), "使用中の写しが消された"
ok.append("G1-D 使用中の写しは片づけで消さない（新しい写し7つの後も残る）")
# 写しが予想の間に変わった → 公開しない（終了 4）
f = next((r9 / "snap" / sid / "data" / "enc").rglob("*.json")); orig = f.read_bytes(); f.write_bytes(orig + b" ")
rc, log = sp("finish", "--root", str(r9), "--id", sid, "--work", str(w), ok=False); assert rc == 4, (rc, log)
assert not (r9 / "pred" / sid).exists(), "変わった写しの予想が公開された"
f.write_bytes(orig)   # 戻しても mtime が変わるので、この写しは以後「公開の後に変わった」として使われない
rc, log = sp("prepare", "--root", str(r9), "--id", sid, "--work", str(w), "--data", str(C / "data"), ok=False); assert rc == 4, (rc, log)
ok.append("G1-D 予想の間に写しが変わったら、予想の出力を公開しない（終了 4）。戻した写しも使わない（終了 4）")
sp("publish", "--root", str(r9), "--data", str(C / "data"), "--odds", str(C / "odds"), "--slot", "1300"); sid = (r9 / "snap" / "LATEST").read_text().strip()
# 写しの中身だけを同じ大きさで書き換え、時刻も戻す（軽い一覧では分からない）→ 予想の後の SHA-256 の比べで止める（終了 4）
sp("prepare", "--root", str(r9), "--id", sid, "--work", str(w), "--data", str(C / "data"))
f2 = next((r9 / "snap" / sid / "data" / "enc").rglob("*.json")); st2 = f2.stat(); o2 = f2.read_bytes()
with open(f2, "r+b") as fh: fh.write(bytes([o2[0] ^ 1]))   # 同じ inode・同じ大きさ
os.utime(f2, ns=(st2.st_atime_ns, st2.st_mtime_ns))
rc, log = sp("finish", "--root", str(r9), "--id", sid, "--work", str(w), ok=False); assert rc == 4, (rc, log)
with open(f2, "r+b") as fh: fh.write(o2[:1])   # 戻す（写しはハードリンクなので、作業木の同じファイルも書き換わっていた）
ok.append("G1-D 写しの中身を同じ大きさ・同じ時刻のまま書き換えても、予想の後の SHA-256 で見つけて公開しない（終了 4）")
sp("publish", "--root", str(r9), "--data", str(C / "data"), "--odds", str(C / "odds"), "--slot", "1301"); sid = (r9 / "snap" / "LATEST").read_text().strip()
# 予想が持ち物の外に書いた → 公開しない（終了 5）
sp("prepare", "--root", str(r9), "--id", sid, "--work", str(w), "--data", str(C / "data"))
g = w / "data" / "enc" / "live" / f"{DATE}.json"; t = g.read_bytes(); g.unlink(); g.write_bytes(t)   # 新しい inode（予想が書いた）
rc, log = sp("finish", "--root", str(r9), "--id", sid, "--work", str(w), ok=False); assert rc == 5, (rc, log)
ok.append("G1-D 予想が持ち物の外（live）に書いたら、出力を公開しない（終了 5）")
# 正しく公開した後、出力が変わった → 作業木へ写さない（終了 6）
sp("prepare", "--root", str(r9), "--id", sid, "--work", str(w), "--data", str(C / "data"))
(w / "cache").mkdir(exist_ok=True); shutil.copytree(C / "cache", w / "cache", dirs_exist_ok=True); rc, log = run("x", w); assert rc == 0, log[-500:]
sp("finish", "--root", str(r9), "--id", sid, "--work", str(w))
pf = next((r9 / "pred" / sid / "data" / "enc" / "pred").rglob("*.json")); po = pf.read_bytes(); pf.write_bytes(po + b" ")
rc, log = sp("collect", "--root", str(r9), "--data", str(C / "data"), ok=False); assert rc == 6, (rc, log)
pf.write_bytes(po)
ok.append("G1-D 公開の後に予想の出力が変わったら、作業木へ写さない（終了 6）")
# 持ち物の外のパスが出力に入った → 写さない（終了 7）
bad = r9 / "pred" / sid / "data" / "enc" / "live" / "x.json"; bad.parent.mkdir(parents=True, exist_ok=True); bad.write_text("{}")
m = json.loads((r9 / "pred" / sid / "MANIFEST.json").read_text())
sys.path.insert(0, str(ROOT / "scripts")); import split8
m["files"] = split8.manifest(r9 / "pred" / sid); (r9 / "pred" / sid / "MANIFEST.json").write_text(json.dumps(m))
rc, log = sp("collect", "--root", str(r9), "--data", str(C / "data"), ok=False); assert rc == 7, (rc, log)
assert not (C / "data" / "enc" / "live" / "x.json").exists()
ok.append("G1-D 予想の出力に持ち物の外のパスがあれば、作業木へ写さない（終了 7）")
for x in ok: print("合格：", x)
print("結果：全項目合格")
shutil.rmtree(W, ignore_errors=True)
