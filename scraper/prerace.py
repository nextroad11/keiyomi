"""発走前データの保存の土台：取得の記録・元の取得データ・連鎖（台帳）・外への控え。

daily.py が1回動くたびに、最後に flush() を呼ぶ。失敗しても取得・予想・通知の本体は止めない（呼ぶ側で try/except）。

残すもの
- 取得の記録   data ブランチ enc/fetchlog/<開催日>.json
    JRA への1回のアクセスごとに、時刻・ページの種類・何回目の試行か・応答の状態・大きさ・成否・かかった時間。
    取れなかった時点（遅れて飛ばした分前）と、取得に失敗した処理も notes として残す。
- 元の取得データ raw-<開催日> ブランチ enc/raw/<開催日>/<連番>_<種類>.json
    取得できたページのバイト列そのまま（gzip して暗号化）。読み取り結果はここから作り直せる。
- 台帳（連鎖）  data ブランチ enc/ledger/<開催日>.json
    予定レースの一覧（最初の1行）と、取得した全ページのハッシュ・大きさ・取得時刻を、前の行までのハッシュとつないで追記する。
- 外への控え   公開の実行ログに「ANCHOR …」の行として、件数と先頭ハッシュ・予定レースの一覧を出す。
    data ブランチの外にあるので、末尾の削除・全部の削除・「書き換えて連鎖ごと計算し直す」改変を、控えとの照合で検知できる。
    控えに出すのはハッシュ・件数・レースID・発走時刻だけ（オッズや予想は出さない）。

取れなかった情報・時刻は埋めない。あとから取れた値で上書きしない。
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
from pathlib import Path

from crypt import decrypt_bytes, encrypt_bytes

JST = dt.timezone(dt.timedelta(hours=9))
SCHEMA = 1
KINDS = {"pw01dli": "開催選択", "pw01drl": "レース一覧", "pw01dde": "出馬表", "pw151ou": "単複オッズ", "pw153ou": "枠連オッズ",
         "pw154ou": "馬連オッズ", "pw155ou": "ワイドオッズ", "pw156ou": "馬単オッズ", "pw157ou": "3連複オッズ", "pw158ou": "3連単オッズ",
         "pw01sli": "結果の開催選択", "pw01srl": "結果一覧", "pw01sde": "結果"}


def _canon(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _link(prev: str, entry: dict) -> str:
    return hashlib.sha256(prev.encode() + _canon({k: v for k, v in entry.items() if k != "h"})).hexdigest()


def kind_of(cname: str) -> str:
    return (cname or "")[:7]


def rid_of(cname: str):
    m = re.search(r"(\d{20,})Z?\d*/[0-9A-F]{2}$", cname or "")
    if not m:
        return None
    d = m.group(1)[-20:]
    return f"{d[12:20]}-{d[0:2]}-{d[10:12]}"


def schedule_of(live: dict) -> list:
    """予定レースの一覧（レースIDと、予定を読んだ時点の発走予定時刻）"""
    return [[rid, r.get("post")] for rid, r in sorted((live or {}).get("races", {}).items())]


def write_raw(R, rel: str, raw: bytes) -> None:
    f = R.data / "enc" / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(encrypt_bytes(R.key, gzip.compress(raw, 6))), encoding="utf-8")


def read_raw(R, rel: str):
    f = R.data / "enc" / rel
    if not f.exists():
        return None
    return gzip.decompress(decrypt_bytes(R.key, json.loads(f.read_text(encoding="utf-8"))))


def head(D, date: str) -> dict:
    led = D.read(f"ledger/{date}.json", None) or {"entries": []}
    e = led["entries"]
    return {"date": date, "n": len(e), "head": e[-1]["h"] if e else ""}


def flush(D, R, date: str, cl, live, notes=None, save_raw=True, now=None, out=print) -> dict:
    """この回の取得（cl.events・cl.pages）を保存し、台帳に追記して、控えの行を出す。
    D: data ブランチの Store、R: 元データ用の Store（無ければ None。そのときはハッシュだけ台帳に残す）。"""
    now = now or dt.datetime.now(JST)
    events, pages, notes = list(getattr(cl, "events", [])), list(getattr(cl, "pages", [])), list(notes or [])
    # 2. 台帳。最初の1行は予定レースの一覧
    led = D.read(f"ledger/{date}.json", None)
    fresh = led is None
    if fresh:
        led = {"schema": SCHEMA, "date": date, "entries": []}
    ent = led["entries"]; n0 = len(ent)

    def add(e):
        e["i"] = len(ent); e["prev"] = ent[-1]["h"] if ent else ""; e["h"] = _link(e["prev"], e); ent.append(e)

    sched = schedule_of(live)
    if not ent and sched:
        add({"type": "schedule", "t": now.isoformat(timespec="seconds"), "races": sched, "sha256": hashlib.sha256(_canon(sched)).hexdigest()})
        out(f"ANCHOR-SCHEDULE {date} races={len(sched)} sha={ent[0]['sha256']} " + " ".join(f"{rid}@{post}" for rid, post in sched))
    def save_log():   # 取得の記録（成功・失敗・やり直し・取れなかった時点）
        if events or notes:
            log = D.read(f"fetchlog/{date}.json", None) or {"schema": SCHEMA, "date": date, "events": [], "notes": []}
            log["events"] += events; log["notes"] += notes
            D.write(f"fetchlog/{date}.json", log, gz=True)

    if not ent:
        save_log()
        return {"n": 0, "head": "", "added": 0}   # 予定が読めていない（開催なし・取得失敗）。台帳は作らない
    # 3. 元の取得データ
    for pg in pages:
        raw = pg["raw"]; k = kind_of(pg["cname"]); i = len(ent)
        rel = f"raw/{date}/{i:05d}_{k}.json" if (R is not None and save_raw) else None
        if rel:
            try:
                write_raw(R, rel, raw)
            except Exception as e:  # noqa: BLE001  元データが書けなくても、ハッシュは台帳に残す
                notes.append({"t": now.isoformat(timespec="seconds"), "type": "raw_write_failed", "err": type(e).__name__}); rel = None
        add({"type": "page", "t": pg["t"], "done": pg.get("done"), "path": pg["path"], "cname": pg["cname"], "kind": k, "rid": rid_of(pg["cname"]),
             "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "file": rel})
    save_log()
    if len(ent) != n0:
        D.write(f"ledger/{date}.json", led, gz=True)
        out(f"ANCHOR {date} n={len(ent)} head={ent[-1]['h']}")
    return {"n": len(ent), "head": ent[-1]["h"], "added": len(ent) - n0}


ANCHOR_RE = re.compile(r"ANCHOR (\d{8}) n=(\d+) head=([0-9a-f]{64})")
SCHED_RE = re.compile(r"ANCHOR-SCHEDULE (\d{8}) races=(\d+) sha=([0-9a-f]{64})((?: \S+@\S+)*)")


def parse_anchors(text: str, date: str) -> dict:
    """実行ログなどの文字から、その開催日の控えを取り出す"""
    a = [(int(n), h) for d, n, h in ANCHOR_RE.findall(text) if d == date]
    s = [(int(n), h, [x.split("@")[0] for x in rest.split()]) for d, n, h, rest in SCHED_RE.findall(text) if d == date]
    return {"anchors": sorted(set(a)), "schedule": s[0] if s else None}


def verify(D, R, date: str, anchors: dict | None = None, check_raw=True) -> list:
    """食い違いの一覧（空なら問題なし）。
    台帳だけで分かるもの：途中の書き換え・並べ替え・途中の削除、元データの書き換え・削除。
    外の控え（anchors = parse_anchors の結果）と照合して分かるもの：末尾の削除、全部の削除、連鎖ごとの計算し直し。"""
    bad = []; led = D.read(f"ledger/{date}.json", None)
    ent = (led or {}).get("entries", [])
    an = (anchors or {}).get("anchors") or []; sc = (anchors or {}).get("schedule")
    if led is None:
        if an or sc:
            bad.append(f"台帳が無い（外の控えには {max([n for n, _ in an], default=0)} 行まである）：全部の削除")
        return bad
    prev = ""
    for i, e in enumerate(ent):
        if e.get("i") != i or e.get("prev") != prev or _link(prev, e) != e.get("h"):
            bad.append(f"台帳の{i}行目：連鎖が切れている（書き換え・並べ替え・途中の削除）")
        prev = e.get("h", "")
        if e.get("type") == "schedule" and hashlib.sha256(_canon(e.get("races"))).hexdigest() != e.get("sha256"):
            bad.append("予定レースの一覧が書き換えられている")
        if e.get("type") == "page" and e.get("file") and check_raw and R is not None:
            try:
                raw = read_raw(R, e["file"])
            except Exception:  # noqa: BLE001
                raw = b""
            if raw is None:
                bad.append(f"台帳の{i}行目：元データのファイルが無い")
            elif hashlib.sha256(raw).hexdigest() != e["sha256"]:
                bad.append(f"台帳の{i}行目：元データが書き換えられている")
    for n, h in an:
        if n > len(ent):
            bad.append(f"外の控えは {n} 行まであるのに、台帳は {len(ent)} 行：末尾の削除")
        elif ent[n - 1]["h"] != h:
            bad.append(f"外の控えの {n} 行目のハッシュが台帳と合わない：書き換えて計算し直した")
    if sc:
        n_r, sha, rids = sc
        first = ent[0] if ent else {}
        if first.get("type") != "schedule" or first.get("sha256") != sha:
            bad.append("予定レースの一覧が外の控えと合わない")
    return bad


def coverage(live: dict, ex_live: dict, tf_marks, ex_marks) -> dict:
    """予定の各レースについて、どの時点が取れたか・取れなかったか（数えるだけ。埋めない）"""
    out = {"races": len((live or {}).get("races", {})), "tf": {}, "ex": {}}
    for m in tf_marks:
        out["tf"][str(m)] = sum(1 for r in live["races"].values() if (r.get("tf") or {}).get(str(m)))
    for m in ex_marks:
        out["ex"][str(m)] = sum(1 for rid in live["races"] if ((ex_live or {}).get("races", {}).get(rid) or {}).get(str(m)))
    return out
