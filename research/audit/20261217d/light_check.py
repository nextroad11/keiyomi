import sys, os, pathlib, tempfile, hashlib, json, shutil, importlib
os.environ.setdefault("APP_PASS", "test-only-not-real"); os.environ["KEIYOMI_DEV"] = "0"
CP = "/tmp/audit4/copy2"
sys.path.insert(0, CP + "/research"); sys.path.insert(0, CP + "/model")
import feats, features as F
print("== キャッシュの鍵（コピー上で試す。追跡ファイルは触らない）"); print("feats の場所", feats.__file__, "ROOT", feats.ROOT)
k0 = feats.cache_key(); res = {}
def chg(path, label):
    p = pathlib.Path(path); o = p.read_bytes(); p.write_bytes(o + b"\n# x\n"); res[label] = feats.cache_key() != k0; p.write_bytes(o)
chg(CP + "/model/features.py", "features.py を変える"); chg(CP + "/research/feats.py", "feats.py を変える")
for f in ("prod.py", "pl.py", "exotic.py", "stage.py"): chg(CP + "/model/" + f, f + " を変える")
tmp = pathlib.Path(CP + "/fake_races.pkl"); tmp.write_bytes(b"abc"); feats.DATA = tmp; res["作業用データ races.pkl を変える"] = feats.cache_key() != k0; feats.DATA = pathlib.Path("/tmp/ten/races.pkl")
feats.ASOF = False; res["設定 ASOF を変える"] = feats.cache_key() != k0; feats.ASOF = True
feats.CUT = "20261101"; res["設定 CUT を変える"] = feats.cache_key() != k0; feats.CUT = "20261113"
print("鍵が変わるか", res, "現在の鍵", k0)
print("== class_level")
cases = ["GI", "GII", "GIII", "G1", "G2", "G3", "GⅠ", "GⅡ", "GⅢ", "ＧⅠ", "ＧⅡ", "ＧⅢ", "JpnI", "JpnII", "Jpn1", "J・GⅠ", "J・GII", "リステッド", "L", "(L)", "オープン", "オープン(L)", "", None, "3歳以上オープン", "GOLD", "G", "GIV", "重賞", "g1", "ＧI", "G Ⅰ", "新馬", "未勝利", "1勝クラス", "１勝クラス", "500万円以下", "3勝クラス", "1600万円以下"]
print({str(c): F.class_level(c, "") for c in cases})
nm = [("オープン", "有馬記念(GI)"), ("オープン", "G1レーシング賞"), ("オープン", "NHKマイルカップ"), ("2勝クラス", "GIIIチャレンジ"), ("オープン", "LGカップ"), ("", "未勝利"), ("オープン", "1勝クラス記念"), (None, None), ("オープン", "ALGIERS"), ("オープン", "ビッグ1勝")]
print({f"{a}|{b}": F.class_level(a, b) for a, b in nm})
print("== snapshot（外の控えとの照合）")
sys.path.insert(0, "/home/claude/rs/scraper"); import snapshot
from store import Store
def fresh(k=3):
    D = Store(pathlib.Path(tempfile.mkdtemp(dir=CP))); d = "20991231"
    for i in range(k): snapshot.save(D, snapshot.build(f"r{i}", d, {"card": {"runners": [{"no": 1}]}}, None, None, [], {"horses": [i]}, {}, {}))
    return D, d
def recompute(D, d):
    c = D.read(f"snap/{d}/chain.json"); prev = ""
    for e in c["entries"]:
        e["sha256"] = snapshot.sha(D.read(f"snap/{d}/{e['rid']}.json")); e["link"] = hashlib.sha256((prev + e["sha256"]).encode()).hexdigest(); prev = e["link"]
    D.write(f"snap/{d}/chain.json", c)
def wipe(D, d):
    for f in (D.data / "enc" / "snap" / d).glob("*.json"): f.unlink()
out = {}
D, d = fresh(); h = snapshot.head(D, d); out["改変なし・控えあり"] = snapshot.verify(D, d, expect_head=h)
D, d = fresh(); h = snapshot.head(D, d); wipe(D, d); out["全ファイル削除・控えあり"] = snapshot.verify(D, d, expect_head=h); out["全ファイル削除・控えなし"] = snapshot.verify(D, d)
D, d = fresh(); c = D.read(f"snap/{d}/chain.json"); c["entries"] = c["entries"][:-1]; D.write(f"snap/{d}/chain.json", c); (D.data / "enc" / "snap" / d / "r2.json").unlink(); out["末尾削除・件数だけ控え(3)"] = snapshot.verify(D, d, expect_count=3); out["末尾削除・レース一覧だけ控え"] = snapshot.verify(D, d, expect_rids=["r0", "r1", "r2"])
D, d = fresh(); x = D.read(f"snap/{d}/r1.json"); x["outputs"]["horses"] = ["改変"]; x["hash"]["outputs"] = snapshot.sha(x["outputs"]); D.write(f"snap/{d}/r1.json", x, gz=True); recompute(D, d)
out["書き換え＋連鎖の再計算・件数だけ控え"] = snapshot.verify(D, d, expect_count=3); out["書き換え＋連鎖の再計算・レース一覧だけ控え"] = snapshot.verify(D, d, expect_rids=["r0", "r1", "r2"])
D, d = fresh(); h2 = snapshot.head(D, d); snapshot.save(D, snapshot.build("r9", d, {"card": {"runners": [{"no": 1}]}}, None, None, [], {"horses": [9]}, {}, {})); out["控えの後に正当な記録を追加（控えが古い）"] = snapshot.verify(D, d, expect_head=h2)
D, d = fresh(); wipe(D, d); out["全削除・控えが空文字（その日の最初の控えより前に消された場合）"] = snapshot.verify(D, d, expect_head="")
for k, v in out.items(): print("  ", k, "→", v if v else "検知なし（空）")
import subprocess; print("snapshot.head / verify / save を呼ぶ場所（テスト以外）:"); print(subprocess.run("grep -rn 'snapshot\\.\\(head\\|verify\\|save\\)\\|import snapshot' /home/claude/rs/model /home/claude/rs/research /home/claude/rs/scraper --include=*.py | grep -v tests/ | cut -c1-160", shell=True, capture_output=True, text=True).stdout or "  なし")
