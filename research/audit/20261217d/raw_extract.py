"""監査役の独立スクリプト：封をした元データを自分で開けて数える。鍵の読み込みは build_workdata.py の先頭（鍵を読む行まで）をそのまま実行して得る（鍵の中身は出力しない）。"""
import sys, json, gzip, io, tarfile, pathlib, pickle, hashlib, collections
src = open("/home/claude/rs/research/build_workdata.py").read().splitlines()
k = next(i for i, l in enumerate(src) if l.startswith("priv = "))
ns = {"__file__": "/home/claude/rs/research/build_workdata.py"}
exec("\n".join(src[:k + 1]), ns)   # import と鍵の読み込みだけ
priv, unseal = ns["priv"], ns["unseal"]
SRC = pathlib.Path("/tmp/ro/reseal"); man = json.loads((SRC / "manifest.json").read_text())
files = sorted(p for p in SRC.glob("*.json") if p.name != "manifest.json")
print("封ファイル", len(files), "manifest の項目", len(man), "差", set(man) ^ {p.stem for p in files})
races = {}; exo = {}; st = collections.Counter(); dayfiles = collections.defaultdict(list); dup = 0; late = []
for f in files:
    b = unseal(priv, json.loads(f.read_text()))
    assert hashlib.sha256(b).hexdigest() == man[f.stem]["sha256"], f.stem
    kind = f.stem.split("_")[0]
    with tarfile.open(fileobj=io.BytesIO(b)) as tf:
        names = tf.getnames(); assert len(names) == man[f.stem]["files"] == len(set(names))
        for m in tf.getmembers():
            raw = tf.extractfile(m).read()
            if raw[:2] == b"\x1f\x8b": raw = gzip.decompress(raw)
            d = json.loads(raw); dayfiles[kind].append(m.name)
            st[kind + " top keys " + ",".join(sorted(d.keys()))] += 1
            if kind == "results":
                for rk, r in d["races"].items():
                    if rk != r["id"]: st["results key!=id"] += 1
                    if r["date"] != m.name[:8]: st["results date!=file"] += 1
                    if m.name[:8] > "20261123": late.append(r["id"]); continue
                    if r["id"] in races: dup += 1
                    races[r["id"]] = r
            else:
                for rk, v in d["races"].items():
                    if rk in exo: st["exotic dup"] += 1
                    exo[rk] = v
print("開催日ファイル", {k: len(v) for k, v in dayfiles.items()}, "results の日付の範囲", min(dayfiles["results"]), max(dayfiles["results"]))
print("期限(20261123)より後のファイル", sorted({x[:8] for x in late}), "そのレース数", len(late))
print("results レース", len(races), "重複", dup, "exotic レース", len(exo)); print(dict(st))
pickle.dump(races, open("/tmp/audit4/raw_races.pkl", "wb")); pickle.dump(exo, open("/tmp/audit4/raw_exo.pkl", "wb"))
# 作業用データとの中身の比較
W = pickle.load(open("/tmp/ten/races.pkl", "rb"))
print("作業用 races.pkl 件数", len(W), "中身が元データと完全一致", len(W) == len(races) and all(races.get(r["id"]) == r for r in W))
del W
E = pickle.load(open("/tmp/ten/ex.pkl", "rb"))
print("作業用 ex.pkl 件数", len(E), "中身が元データと完全一致", E == exo)
