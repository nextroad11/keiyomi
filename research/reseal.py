"""研究用の控えを作り直す（GitHub Actions 内で実行）。
本番の暗号化データ（data/enc/results, odds/enc/exotic）を合言葉で開け、年ごとにまとめて
keys/research_pub.txt の公開鍵で封をし、research-out/reseal/ に置く。平文は保存しない。ログには件数だけ出す。"""
import io, json, sys, tarfile, pathlib, hashlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scraper"))
from crypt import _pass, data_key, decrypt_bytes, seal

src = {"results": pathlib.Path(sys.argv[1]) / "enc" / "results", "exotic": pathlib.Path(sys.argv[2]) / "enc" / "exotic"}
out = pathlib.Path(sys.argv[3]); out.mkdir(parents=True, exist_ok=True)
pub = pathlib.Path(sys.argv[4]).read_text().strip(); key = data_key(_pass()); manifest = {}
for kind, d in src.items():
    years = {}
    for f in sorted(d.glob("*.json")):
        years.setdefault(f.stem[:4], []).append(f)
    for y, fs in years.items():
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tf:
            for f in fs:
                raw = decrypt_bytes(key, json.loads(f.read_text(encoding="utf-8")))
                ti = tarfile.TarInfo(f.name); ti.size = len(raw); tf.addfile(ti, io.BytesIO(raw))
        b = buf.getvalue()
        (out / f"{kind}_{y}.json").write_text(json.dumps(seal(pub, b)), encoding="utf-8")
        manifest[f"{kind}_{y}"] = {"files": len(fs), "sha256": hashlib.sha256(b).hexdigest()}
        print(kind, y, len(fs), "files", flush=True)
(out / "manifest.json").write_text(json.dumps(manifest, indent=1))
