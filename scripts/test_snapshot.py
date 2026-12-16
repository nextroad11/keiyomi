"""予測時点の記録（model/snapshot.py）のテスト。合言葉は試験用の値を使う（本物は使わない）。
使い方：APP_PASS=試験用 python3 scripts/test_snapshot.py"""
import os, sys, json, tempfile, pathlib, datetime as dt
os.environ.setdefault("APP_PASS", "test-only-not-real")
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import snapshot  # noqa: E402
from store import Store  # noqa: E402

tmp = pathlib.Path(tempfile.mkdtemp()); D = Store(tmp); date = "20991231"
r = {"post": "15:40", "card": {"name": "試験", "runners": [{"no": i, "name": f"馬{i}"} for i in range(1, 9)]}}
tf = {"at": "15:34:10", "mins": 5.8, "odds": {str(i): {"win": 2.0 + i, "body": 480 + i} for i in range(1, 9)}}
ex = {"at": "15:34:40", "mins": 5.3, "nos": list(range(1, 9)), "tri": "AAAA", "trio": "AAAA", "pairs": {"馬連": "AAAA"}}
feats = [{"no": i, "odds": 2.0 + i, "z_fig_mean": 0.1 * i} for i in range(1, 9)]
p = {"horses": [{"no": 1, "ai": 0.3}], "trio": [{"c": "1-2-3", "p": 0.05, "o": 30.0}], "tri": [], "pat": {}, "ver": "v7+test"}
model = {"version": "2099-12-30 20:00", "fig_end": "20991230", "train": ["20960301", "20991230"], "W3": [1.0], "WM": [1.0], "BW": {}, "ST": {}}
now = dt.datetime(2099, 12, 31, 15, 35, tzinfo=snapshot.JST)

s1 = snapshot.build("20991231-06-11", date, r, tf, ex, feats, p, model, {"rules": {}}, now=now)
assert s1["missing"] == ["馬場情報（この記録には入っていない）"], s1["missing"]
assert s1["times"] == {"win_at": "15:34:10", "win_mins": 5.8, "exotic_at": "15:34:40", "exotic_mins": 5.3}
assert "result" not in json.dumps(s1) and "pay" not in s1["inputs"]            # 結果は入れない
assert snapshot.save(D, s1) is True
# 上書き禁止：同じレースをもう一度（中身を変えて）保存しようとしても書かれない
s1b = snapshot.build("20991231-06-11", date, r, tf, ex, feats, dict(p, trio=[]), model, {"rules": {}}, now=now)
assert snapshot.save(D, s1b) is False
assert D.read(f"snap/{date}/20991231-06-11.json")["outputs"]["trio"] == p["trio"]
# 取れなかった情報は埋めずに missing に書く
s2 = snapshot.build("20991231-06-12", date, r, None, None, [], {"horses": []}, model, {"rules": {}}, late=True, now=now)
assert s2["inputs"]["win"] is None and s2["inputs"]["exotic"] is None and s2["late"] is True
assert set(s2["missing"]) >= {"単勝オッズ・馬体重", "3連単・3連複オッズ", "特徴量"}, s2["missing"]
assert snapshot.save(D, s2) is True
s3 = snapshot.build("20991231-06-10", date, r, tf, dict(ex, pairs=None), feats, p, model, {"rules": {}}, now=now)
assert "ほかの券種のオッズ" in s3["missing"] and snapshot.save(D, s3) is True
assert snapshot.verify(D, date) == [], snapshot.verify(D, date)
# 書き換えの検知
x = D.read(f"snap/{date}/20991231-06-12.json"); x["outputs"]["horses"] = [{"no": 9}]; D.write(f"snap/{date}/20991231-06-12.json", x, gz=True)
v = snapshot.verify(D, date); assert any("書き換え" in m for m in v) and any("outputs のハッシュ" in m for m in v), v
D.write(f"snap/{date}/20991231-06-12.json", s2, gz=True); assert snapshot.verify(D, date) == []
# 削除の検知。消された記録は書き直されない
(tmp / "enc" / "snap" / date / "20991231-06-11.json").unlink()
assert any("消されている" in m for m in snapshot.verify(D, date)); assert snapshot.save(D, s1) is False
D.write(f"snap/{date}/20991231-06-11.json", s1, gz=True); assert snapshot.verify(D, date) == []
# 連鎖の途中を抜く・順番を変える・連鎖に無い記録を足す
c = D.read(f"snap/{date}/chain.json"); c2 = dict(c, entries=[c["entries"][0], c["entries"][2]]); D.write(f"snap/{date}/chain.json", c2)
v = snapshot.verify(D, date); assert any("連鎖が切れている" in m for m in v) and any("連鎖に無い記録" in m for m in v), v
D.write(f"snap/{date}/chain.json", dict(c, entries=c["entries"][::-1])); assert any("連鎖が切れている" in m for m in snapshot.verify(D, date))
D.write(f"snap/{date}/chain.json", c); assert snapshot.verify(D, date) == []
# 置いてあるファイルは暗号化されている（平文が見えない）
raw = (tmp / "enc" / "snap" / date / "20991231-06-11.json").read_text(); assert "馬1" not in raw and set(json.loads(raw)) == {"v", "iv", "ct"}
# predict.py からの呼び出し（失敗しても例外を外に出さない）
import predict  # noqa: E402
predict._snap_save(D, "20991231-06-09", date, r, {"tf": tf, "ex": ex, "feats": feats, "probs": {"nos": [1, 2, 3]}}, p, model, late=False)
assert D.read(f"snap/{date}/20991231-06-09.json")["config"]["real_buy"] is False and snapshot.verify(D, date) == []
predict._snap_save(None, "x", date, r, None, p, model, late=False)   # 保存先が壊れていても止まらない
print("合格：予測時点の記録（上書き禁止・欠けの明記・暗号化・書き換え/削除/順番変更の検知・失敗しても止まらない）")

# ---- 外の控えとの照合（外部監査 指摘2、独立監査 2026-12-17 の指摘）：末尾の削除・全部の削除・連鎖ごとの計算し直しは、控えがあれば分かる
import shutil, hashlib  # noqa: E402
sys.path.insert(0, str(ROOT / "scraper")); import prerace  # noqa: E402
tmp3 = pathlib.Path(tempfile.mkdtemp()); D3 = Store(tmp3); heads = []
for i in range(1, 5):
    assert snapshot.save(D3, snapshot.build(f"20991231-06-{i:02d}", date, r, tf, ex, feats, p, model, {"rules": {}}, now=now)); h = snapshot.head(D3, date); heads.append((h["count"], h["head"]))
rids = [f"20991231-06-{i:02d}" for i in range(1, 5)]
assert snapshot.verify(D3, date, expect_head=snapshot.head(D3, date), expect_rids=rids) == [] and prerace.verify_snap_anchors(D3, date, heads) == []
def cp():
    t = pathlib.Path(tempfile.mkdtemp()) / "d"; shutil.copytree(tmp3, t); return Store(t)
def rechain(S, entries):
    prev = ""
    for e in entries: e["link"] = hashlib.sha256((prev + e["sha256"]).encode()).hexdigest(); prev = e["link"]
    S.write(f"snap/{date}/chain.json", {"schema": 1, "date": date, "entries": entries})
last = {"head": heads[-1][1], "count": heads[-1][0]}
S = cp(); c = S.read(f"snap/{date}/chain.json"); (S.data / "enc" / "snap" / date / f"{rids[-1]}.json").unlink(); rechain(S, c["entries"][:-1])      # 末尾の削除
assert snapshot.verify(S, date) == [] and snapshot.verify(S, date, expect_head=last) and prerace.verify_snap_anchors(S, date, heads) and snapshot.verify(S, date, expect_rids=rids)
S = cp(); shutil.rmtree(S.data / "enc" / "snap" / date)                                                                                       # 全部の削除
assert snapshot.verify(S, date) == [] and snapshot.verify(S, date, expect_head=last) and prerace.verify_snap_anchors(S, date, heads)
S = cp(); c = S.read(f"snap/{date}/chain.json"); s2 = S.read(f"snap/{date}/{rids[1]}.json"); s2["outputs"]["trio"] = []; s2["hash"]["outputs"] = snapshot.sha(s2["outputs"])
S.write(f"snap/{date}/{rids[1]}.json", s2, gz=True); c["entries"][1]["sha256"] = snapshot.sha(s2); rechain(S, c["entries"])                    # 書き換えて計算し直し
assert snapshot.verify(S, date) == [] and snapshot.verify(S, date, expect_head=last) and len(prerace.verify_snap_anchors(S, date, heads)) == 3
assert prerace.verify_snap_anchors(S, date, heads[:1]) == []     # 書き換えより前の控えしか無ければ分からない（限界）
print("合格：外の控えとの照合（末尾の削除・全部の削除・計算し直しを検知。控えが無い・古い控えだけでは検知できないことも確認）")
