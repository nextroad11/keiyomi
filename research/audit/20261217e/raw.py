# 監査役：封をした元データを自分で開けて、払戻・着順・取消・3連系オッズを取り出す（/tmp/audit9/raw_pay.pkl）。鍵の中身は出力しない。
import sys, json, gzip, io, tarfile, pathlib, pickle
sys.path.insert(0, "/home/claude/rs/scraper")
from crypt import unseal
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
priv = X25519PrivateKey.from_private_bytes(bytes.fromhex(pathlib.Path("~/.keiyomi/research_priv.hex").expanduser().read_text().strip()))
out = {}
for f in sorted(pathlib.Path("/tmp/ro/reseal").glob("results_*.json")):
    b = unseal(priv, json.loads(f.read_text()))
    with tarfile.open(fileobj=io.BytesIO(b)) as tf:
        for m in tf.getmembers():
            raw = tf.extractfile(m).read()
            if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
            for r in json.loads(raw)["races"].values():
                out[r["id"]] = {"date": r["date"], "pay": {k: [(x["combo"], x["yen"]) for x in v] for k, v in (r.get("pay") or {}).items() if k in ("3連複", "3連単")},
                                "run": [(x["no"], x.get("pos"), x.get("pos_text")) for x in r["runners"]]}
    print(f.stem, len(out), flush=True)
pickle.dump(out, open("/tmp/audit9/raw_pay.pkl", "wb"))
