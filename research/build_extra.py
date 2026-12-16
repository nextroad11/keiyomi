"""追加の元データ（封をして research-out に置いたもの）から、作業用のファイルを作る。完全再現の手順の一部（build_workdata.py の後に実行）。
 1. レースの格：research-out/grades（JRA 公式「重賞・オープン特別レーティング」の月ごとのページ）→ /tmp/ten/grades_table.json・grades.json
 2. 確定の枠連・馬連・ワイド・馬単オッズ：research-out/reseal_pairs → /tmp/ten/pairs.pkl（市場基準モデル D 用）
段ごとの件数とハッシュを出す。"""
import sys, json, gzip, io, tarfile, pathlib, pickle, hashlib, collections, shutil, tempfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper")); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from crypt import unseal
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
import grades

RO = pathlib.Path("/tmp/ro"); OUT = pathlib.Path("/tmp/ten")
priv = X25519PrivateKey.from_private_bytes(bytes.fromhex(pathlib.Path("~/.keiyomi/research_priv.hex").expanduser().read_text().strip()))
sha = lambda p: hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()

# 1. 格
man = json.loads((RO / "grades" / "manifest.json").read_text()); tmp = pathlib.Path(tempfile.mkdtemp(prefix="grades_raw_")); n = 0
for f in sorted((RO / "grades").glob("grades_*.json")):
    b = unseal(priv, json.loads(f.read_text())); y = f.stem.split("_")[1]
    assert hashlib.sha256(b).hexdigest() == man["years"][y]["sha256"], f"{f.stem}: 封の中身のハッシュが manifest と違う"
    with tarfile.open(fileobj=io.BytesIO(b)) as tf:
        for m in tf.getmembers():
            raw = tf.extractfile(m).read(); name = pathlib.Path(m.name).name
            want = {g["page"]: g["sha256"] for g in man["years"][y]["got"]}[name[5:-5]]
            assert hashlib.sha256(raw).hexdigest() == want, name
            (tmp / name).write_bytes(raw); n += 1
print("格の元ページ", n, "（取得日時", man["fetched_at"], "、取得できなかったページ", sum(len(v["miss"]) for v in man["years"].values()), "）")
grades.parse(tmp, OUT / "grades_table.json"); grades.match(OUT / "grades_table.json", OUT / "grades.json"); shutil.rmtree(tmp)
print("grades_table.json sha256", sha(OUT / "grades_table.json")); print("grades.json sha256", sha(OUT / "grades.json"))

# 2. 枠連・馬連・ワイド・馬単
man = json.loads((RO / "reseal_pairs" / "manifest.json").read_text()); pairs = {}; st = collections.Counter()
for f in sorted((RO / "reseal_pairs").glob("pairs_*.json")):
    b = unseal(priv, json.loads(f.read_text())); assert hashlib.sha256(b).hexdigest() == man[f.stem]["sha256"], f.stem
    with tarfile.open(fileobj=io.BytesIO(b)) as tf:
        mem = tf.getmembers(); assert len(mem) == man[f.stem]["files"]
        for m in mem:
            raw = tf.extractfile(m).read()
            if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
            for rid, v in json.loads(raw)["races"].items():
                pairs[rid] = v; st["レース"] += 1
                for k in ("waku", "umaren", "wide", "umatan"): st[k + " あり"] += bool(v.get(k))
            st["開催日ファイル"] += 1
pickle.dump(pairs, open(OUT / "pairs.pkl", "wb")); print("枠連・馬連・ワイド・馬単", dict(st)); print("pairs.pkl sha256", sha(OUT / "pairs.pkl"))
