"""第8回 A（ゲート G1）：取得と予測の分離の部品。設計は docs/SPEC_split_v8.md。

使い方（ワークフローの中、config/split.json に "split": true があるときだけ）：
  python3 scripts/split8.py publish  --root R --data data --odds odds --slot HHMM   取得係：不変の写しを作って ID を公開
  python3 scripts/split8.py prepare  --root R --id ID --work W                      予想係：写しから作業場所を作る
  python3 scripts/split8.py finish   --root R --id ID --work W                      予想係：写しが変わっていないか確かめ、出力を公開
  python3 scripts/split8.py collect  --root R --data data                           保存係：最新の予想の出力を作業木へ写す
  python3 scripts/split8.py status   --root R                                       状態を表示
R の中：snap/<ID>/（写し）、snap/LATEST、pred/<ID>/（予想係の出力）、pred/LATEST、log.jsonl（記録）、inuse/<ID>（使用中の印）

決まり：
- 写しは data/enc・odds/enc のハードリンク。取得係の書き込みは一時ファイルからの付け替え（scraper/store.py の _atomic_write）なので、写しの中身は変わらない。
  写しの中身は MANIFEST（パス・大きさ・SHA-256）で確かめ、予想の後にもう一度確かめる。変わっていたらその予想の出力は公開しない。
- 予想係の持ち物（OWN）は、写しにはハードリンクで入れず、前の予想の出力（無ければ作業木）からの本物の写しを使う。
- 公開は一時の名前で作ってから名前を付け替える（原子的）。LATEST も一時ファイルからの付け替え。
- 予想係の持ち物以外を collect で作業木に写すことはしない（パスの検査で止める）。
"""
import argparse, datetime as dt, hashlib, json, os, shutil, sys, time
from pathlib import Path

JST = dt.timezone(dt.timedelta(hours=9))
OWN = ("pred", "virt", "paper", "snap")   # 予想係の持ち物（data ブランチの enc/ と dev/ の下）
KEEP = 5


def now():
    return dt.datetime.now(JST).isoformat(timespec="milliseconds")


def log(root, **kw):
    with open(Path(root) / "log.jsonl", "a") as f:
        f.write(json.dumps({"t": now(), **kw}, ensure_ascii=False) + "\n")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def manifest(d, full=True):
    """パスごとに [大きさ, SHA-256]（full）または [大きさ, mtime_ns, inode]（軽い一覧。取得係が毎分作る）"""
    out = {}
    for p in sorted(Path(d).rglob("*")):
        if p.is_file() and not p.name.startswith("MANIFEST"):
            st = p.stat(); out[str(p.relative_to(d))] = [st.st_size, sha(p)] if full else [st.st_size, st.st_mtime_ns, st.st_ino]
    return out


def put_atomic(path, text):
    tmp = Path(str(path) + f".tmp{os.getpid()}")
    tmp.write_text(text); os.replace(tmp, path)


def own(rel):
    """data の enc/・dev/ の下のパスが予想係の持ち物か"""
    parts = Path(rel).parts
    return len(parts) >= 2 and parts[0] in ("enc", "dev") and parts[1] in OWN


def publish(a):
    root = Path(a.root); (root / "snap").mkdir(parents=True, exist_ok=True)
    t0 = time.time(); day = dt.datetime.now(JST).strftime("%Y%m%d")
    n = 1
    while (root / "snap" / f"{day}T{a.slot}-{n}").exists():
        n += 1
    sid = f"{day}T{a.slot}-{n}"; tmp = root / "snap" / f".{sid}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    for name, src in (("data", Path(a.data) / "enc"), ("odds", Path(a.odds) / "enc")):
        if not src.exists():
            continue
        dst = tmp / name / "enc"; dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst, copy_function=os.link, ignore=shutil.ignore_patterns("*.tmp", "*.tmp*"))
    m = manifest(tmp, full=False)   # 取得係の時間を使わないよう軽い一覧だけ。SHA-256 は予想係が裏で計算する
    (tmp / "MANIFEST.json").write_text(json.dumps({"id": sid, "slot": a.slot, "published_at": None, "files": m}, ensure_ascii=False))
    os.replace(tmp, root / "snap" / sid)
    meta = json.loads((root / "snap" / sid / "MANIFEST.json").read_text()); meta["published_at"] = now()
    (root / "snap" / sid / "MANIFEST.json").write_text(json.dumps(meta, ensure_ascii=False))
    put_atomic(root / "snap" / "LATEST", sid)
    log(root, who="取得係", what="公開", id=sid, files=len(m), secs=round(time.time() - t0, 3))
    # 古い写しを片づける（使用中の印があるものは残す）
    ids = sorted((p.name for p in (root / "snap").iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda x: (root / "snap" / x).stat().st_mtime)
    inuse = {p.name for p in (root / "inuse").iterdir()} if (root / "inuse").exists() else set()
    for old in ids[:-KEEP]:
        if old not in inuse:
            shutil.rmtree(root / "snap" / old, ignore_errors=True)
    print(sid)


def prepare(a):
    root = Path(a.root); snap = root / "snap" / a.id; work = Path(a.work)
    (root / "inuse").mkdir(exist_ok=True); (root / "inuse" / a.id).write_text(now())
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(snap / "data", work / "data", copy_function=os.link, ignore=lambda d, names: [n for n in names if own(os.path.relpath(os.path.join(d, n), snap / "data"))])
    if (snap / "odds").exists():
        shutil.copytree(snap / "odds", work / "odds", copy_function=os.link)
    # 予想係の持ち物：前の予想の出力から（無ければ作業木から）本物の写し
    prev = (root / "pred" / "LATEST").read_text().strip() if (root / "pred" / "LATEST").exists() else None
    src = root / "pred" / prev / "data" if prev else Path(a.data)
    for top in ("enc", "dev"):
        for o in OWN:
            s = src / top / o
            if s.exists():
                shutil.copytree(s, work / "data" / top / o, dirs_exist_ok=True)
    (work / "data" / "dev").mkdir(parents=True, exist_ok=True)
    meta = json.loads((snap / "MANIFEST.json").read_text())
    if manifest(snap, full=False) != meta["files"]:
        log(root, who="予想係", what="写しが公開の後に変わった（使わない）", id=a.id); (root / "inuse" / a.id).unlink(missing_ok=True); sys.exit(4)
    (work / "SNAP_SHA.json").write_text(json.dumps(manifest(snap), ensure_ascii=False))   # 予想の前の中身（SHA-256）
    log(root, who="予想係", what="作業場所", id=a.id, own_from=prev or "作業木")


def finish(a):
    root = Path(a.root); snap = root / "snap" / a.id; work = Path(a.work)
    meta = json.loads((snap / "MANIFEST.json").read_text())
    before = json.loads((work / "SNAP_SHA.json").read_text()); now_m = manifest(snap)
    if now_m != before or manifest(snap, full=False) != meta["files"]:
        diff = sorted(set((k, tuple(v)) for k, v in now_m.items()) ^ set((k, tuple(v)) for k, v in before.items()), key=str)[:5]
        log(root, who="予想係", what="写しが変わった（出力を公開しない）", id=a.id, diff=[str(x)[:120] for x in diff])
        print("写しが変わった：出力を公開しない", file=sys.stderr); (root / "inuse" / a.id).unlink(missing_ok=True); sys.exit(4)
    # 予想係の持ち物以外が作業場所の中で書き換わっていないか（予想が持ち物の外に書いた）
    wrote = []
    for top, base in (("data", work / "data"), ("odds", work / "odds")):
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file():
                rel = str(p.relative_to(base))
                if rel.startswith("SNAP_SHA") or (top == "data" and own(rel)):
                    continue
                s = snap / top / rel
                if not s.exists() or os.stat(p).st_ino != os.stat(s).st_ino:
                    wrote.append(f"{top}/{rel}")
    if wrote:
        log(root, who="予想係", what="持ち物の外に書いた（出力を公開しない）", id=a.id, paths=wrote[:10])
        print("持ち物の外に書いた：", wrote[:10], file=sys.stderr); (root / "inuse" / a.id).unlink(missing_ok=True); sys.exit(5)
    tmp = root / "pred" / f".{a.id}.tmp"; shutil.rmtree(tmp, ignore_errors=True)
    for top in ("enc", "dev"):
        for o in OWN:
            s = work / "data" / top / o
            if s.exists():
                shutil.copytree(s, tmp / "data" / top / o)
    (tmp / "MANIFEST.json").write_text(json.dumps({"id": a.id, "snap_published_at": meta.get("published_at"), "files": manifest(tmp)}, ensure_ascii=False))
    (root / "pred").mkdir(exist_ok=True)
    dst = root / "pred" / a.id; shutil.rmtree(dst, ignore_errors=True); os.replace(tmp, dst)
    put_atomic(root / "pred" / "LATEST", a.id)
    (root / "inuse" / a.id).unlink(missing_ok=True)
    ids = sorted((p.name for p in (root / "pred").iterdir() if p.is_dir() and not p.name.startswith(".")), key=lambda x: (root / "pred" / x).stat().st_mtime)
    for old in ids[:-KEEP]:
        shutil.rmtree(root / "pred" / old, ignore_errors=True)
    log(root, who="予想係", what="公開", id=a.id)


def collect(a):
    root = Path(a.root)
    if not (root / "pred" / "LATEST").exists():
        print("予想の出力がまだ無い"); return
    pid = (root / "pred" / "LATEST").read_text().strip(); src = root / "pred" / pid / "data"
    meta = json.loads((root / "pred" / pid / "MANIFEST.json").read_text())
    if manifest(root / "pred" / pid) != meta["files"]:
        log(root, who="保存係", what="予想の出力が公開の後に変わった（写さない）", id=pid); sys.exit(6)
    n = 0
    for p in sorted(src.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(src))
            if not own(rel):   # 持ち物の外は写さない
                log(root, who="保存係", what="持ち物の外のパス（写さない）", id=pid, path=rel); sys.exit(7)
            d = Path(a.data) / rel; d.parent.mkdir(parents=True, exist_ok=True)
            if not d.exists() or d.read_bytes() != p.read_bytes():
                tmp = d.with_name(d.name + ".tmp8"); shutil.copyfile(p, tmp); os.replace(tmp, d); n += 1
    log(root, who="保存係", what="作業木へ写した", id=pid, files=n)
    print(f"予想 {pid} を作業木へ（{n} ファイル）")


def status(a):
    root = Path(a.root)
    for k in ("snap", "pred"):
        f = root / k / "LATEST"; print(k, f.read_text().strip() if f.exists() else "なし")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--root", default="/tmp/keiyomi8")
    for k in ("data", "odds", "slot", "id", "work"):
        ap.add_argument("--" + k)
    a = ap.parse_args(); Path(a.root).mkdir(parents=True, exist_ok=True)
    {"publish": publish, "prepare": prepare, "finish": finish, "collect": collect, "status": status}[a.cmd](a)
