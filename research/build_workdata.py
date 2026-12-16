"""元データ（封をして research-out に置いたもの）から、検証の作業用データ /tmp/ten/races.pkl・ex.pkl を作り直す。
段ごとの件数・除外・ハッシュを出す。封を開ける鍵は作業環境にだけある（~/.keiyomi/research_priv.hex）。
元データ：本番の data ブランチ enc/results と odds ブランチ enc/exotic を、GitHub Actions（research-reseal.yml）が年ごとにまとめて封をしたもの。
注意：ここより前（JRA 公式サイトからの取得と保存）は本番の取得コードの範囲で、この手順では再現しない。"""
import sys, json, gzip, io, tarfile, pathlib, pickle, hashlib, collections
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper"))
from crypt import unseal
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

SRC = pathlib.Path("/tmp/ro/reseal"); OUT = pathlib.Path("/tmp/ten"); OUT.mkdir(exist_ok=True); CUT = "20261123"
priv = X25519PrivateKey.from_private_bytes(bytes.fromhex(pathlib.Path("~/.keiyomi/research_priv.hex").expanduser().read_text().strip()))
man = json.loads((SRC / "manifest.json").read_text()); print("元データ manifest sha256", hashlib.sha256((SRC / "manifest.json").read_bytes()).hexdigest())
races, ex = [], {}; st = collections.Counter(); ids = collections.Counter()
for f in sorted(SRC.glob("*_*.json")):
    b = unseal(priv, json.loads(f.read_text())); h = hashlib.sha256(b).hexdigest()
    assert h == man[f.stem]["sha256"], f"{f.stem}: 封の中身のハッシュが manifest と違う"
    with tarfile.open(fileobj=io.BytesIO(b)) as tf:
        mem = tf.getmembers(); assert len(mem) == man[f.stem]["files"]
        for m in mem:
            raw = tf.extractfile(m).read()
            if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
            d = json.loads(raw); kind = f.stem.split("_")[0]; st[f"{kind} 開催日ファイル"] += 1
            if kind == "results":
                if m.name[:8] > CUT: st["results 期限より後で除外（開催日ファイル）"] += 1; continue
                for r in d["races"].values(): races.append(r); ids[r["id"]] += 1
            else:
                for k, v in d["races"].items(): ex[k] = v; st["exotic レース"] += 1
    print(f.stem, "sha256一致", man[f.stem]["files"], "ファイル", flush=True)
dup = sum(1 for v in ids.values() if v > 1); st["results レース"] = len(races); st["results レースIDの重複"] = dup
assert dup == 0, "同じレースIDが2回ある"
st["結果の無いレース（払戻の記録なし）"] = sum(1 for r in races if not r.get("pay")); st["障害"] = sum(1 for r in races if r.get("surface") == "障害")
st["確定3連系オッズの無いレース（平地・払戻あり）"] = sum(1 for r in races if r.get("pay") and r.get("surface") != "障害" and r["id"] not in ex)
st["確定単勝オッズの無いレース"] = sum(1 for r in races if not r.get("odds_final"))
nr = sum(len(r["runners"]) for r in races); st["出走（馬×レース）"] = nr
for k in ("pos", "time", "f3", "corner", "body", "hid", "jockey", "trainer", "weight"):
    st[f"欠け {k}"] = sum(1 for r in races for x in r["runners"] if x.get(k) in (None, ""))
st.update({f"着順なしの内訳 {k}": v for k, v in collections.Counter(x.get("pos_text") for r in races for x in r["runners"] if x.get("pos") is None).items()})
pickle.dump(races, open(OUT / "races.pkl", "wb")); pickle.dump(ex, open(OUT / "ex.pkl", "wb"))
print("期間", min(r["date"] for r in races), "〜", max(r["date"] for r in races))
for k, v in st.items(): print(f"  {k}: {v}" + (f"（{v/nr:.2%}）" if k.startswith("欠け") else ""))
