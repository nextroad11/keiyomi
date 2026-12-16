"""確定の枠連・馬連・ワイド・馬単オッズ（本番の odds ブランチ enc/pairs）を、研究用に封をし直す（GitHub Actions 内で実行）。
市場基準モデル D（単勝＋複勝＋馬連・ワイド）のため。本番データは読むだけ。平文は保存しない。ログには件数だけ出す。
使い方：python research/reseal_pairs.py src_odds out/reseal_pairs keys/research_pub.txt"""
import io, json, sys, tarfile, pathlib, hashlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper"))
from crypt import _pass, data_key, decrypt_bytes, seal

src = pathlib.Path(sys.argv[1]) / "enc" / "pairs"; out = pathlib.Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
pub = pathlib.Path(sys.argv[3]).read_text().strip(); key = data_key(_pass()); manifest = {}; years = {}
for f in sorted(src.glob("*.json")):
    years.setdefault(f.stem[:4], []).append(f)
for y, fs in years.items():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for f in fs:
            raw = decrypt_bytes(key, json.loads(f.read_text(encoding="utf-8")))
            ti = tarfile.TarInfo(f.name); ti.size = len(raw); tf.addfile(ti, io.BytesIO(raw))
    b = buf.getvalue()
    (out / f"pairs_{y}.json").write_text(json.dumps(seal(pub, b)), encoding="utf-8")
    manifest[f"pairs_{y}"] = {"files": len(fs), "sha256": hashlib.sha256(b).hexdigest()}
    print("pairs", y, len(fs), "files", flush=True)
(out / "manifest.json").write_text(json.dumps(manifest, indent=1))
