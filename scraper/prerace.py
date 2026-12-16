"""発走前データの保存の土台：取得の記録・元の取得データ・連鎖（台帳）・外への控え。

daily.py が1回動くたびに、最後に flush() を呼ぶ。失敗しても取得・予想・通知の本体は止めない（呼ぶ側で try/except）。

残すもの（どれも追記だけ。既にあるファイルは書き直さない。head.json だけは毎回書き直す小さなファイル）
- 取得の記録   data ブランチ enc/fetchlog/<開催日>/<連番>.json
    JRA への1回のアクセスごとに、時刻・ページの種類・何回目の試行か・応答の状態・大きさ・成否・かかった時間。
    取れなかった時点（遅れて飛ばした分前）と、取得に失敗した処理も notes として残す。
- 元の取得データ raw-<開催日> ブランチ enc/raw/<開催日>/<ハッシュの先頭16桁>_<種類>.json
    取得できたページのバイト列そのまま（gzip して暗号化）。読み取り結果はここから作り直せる。名前は中身のハッシュで決まる。
- 台帳（連鎖）  data ブランチ enc/ledger/<開催日>/<連番>.json と head.json
    予定レースの一覧（最初の1行）と、取得した全ページのハッシュ・大きさ・取得時刻を、前の行までのハッシュとつないで追記する。
    1回の実行で増えた行だけを、新しい連番のファイルに書く。head.json は行数と先頭ハッシュ。
- 外への控え   公開の実行ログに出す行。data ブランチの外にあるので、末尾の削除・全部の削除・「書き換えて連鎖ごと計算し直す」改変を、
    控えとの照合で検知できる。出すのはハッシュ・件数・レースID・発走時刻だけ（オッズや予想は出さない）。
    ANCHOR-SCHEDULE … 予定レースの一覧（台帳を作ったとき）
    ANCHOR / ANCHOR-SNAP … 台帳／予測時点の記録の行数と先頭ハッシュ。data ブランチへの保存（push）が成功した直後に、
                           ワークフローが `python scraper/prerace.py anchor` で出す（保存されていない状態の控えは出さない）。

時刻の意味：t は要求を出す直前、done は応答を受け取った直後の、実行機の時計（JRA 側の時刻や第三者の時刻証明ではない）。
取れなかった情報・時刻は埋めない。あとから取れた値で上書きしない。
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

from crypt import decrypt_bytes, encrypt_bytes

JST = dt.timezone(dt.timedelta(hours=9))
SCHEMA = 2
KINDS = {"pw01dli": "開催選択", "pw01drl": "レース一覧", "pw01dde": "出馬表", "pw151ou": "単複オッズ", "pw153ou": "枠連オッズ",
         "pw154ou": "馬連オッズ", "pw155ou": "ワイドオッズ", "pw156ou": "馬単オッズ", "pw157ou": "3連複オッズ", "pw158ou": "3連単オッズ",
         "pw01sli": "結果の開催選択", "pw01srl": "結果一覧", "pw01sde": "結果"}
RACE_KINDS = {"pw01dde", "pw151ou", "pw153ou", "pw154ou", "pw155ou", "pw156ou", "pw157ou", "pw158ou", "pw01sde"}   # 1レースに1つのページ


def _canon(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def _link(prev: str, entry: dict) -> str:
    return hashlib.sha256(prev.encode() + _canon({k: v for k, v in entry.items() if k != "h"})).hexdigest()


def kind_of(cname: str) -> str:
    return (cname or "")[:7]


def rid_of(cname: str):
    """レースごとのページだけ、cname からレースIDを作る（一覧などのページには付けない）"""
    if kind_of(cname) not in RACE_KINDS:
        return None
    m = re.search(r"(\d{20,})Z?\d*/[0-9A-F]{2}$", cname or "")
    if not m:
        return None
    d = m.group(1)[-20:]
    return f"{d[12:20]}-{d[0:2]}-{d[10:12]}"


def schedule_of(live: dict) -> list:
    """予定レースの一覧（レースIDと、予定を読んだ時点の発走予定時刻）"""
    return [[rid, r.get("post")] for rid, r in sorted((live or {}).get("races", {}).items())]


def _write(S, rel: str, obj) -> None:
    """暗号化して書く（開発用の控え dev/ は作らない。data を重くしないため）"""
    f = S.data / "enc" / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(encrypt_bytes(S.key, gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6))), encoding="utf-8")


def write_raw(R, rel: str, raw: bytes) -> None:
    f = R.data / "enc" / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(encrypt_bytes(R.key, gzip.compress(raw, 6))), encoding="utf-8")


def read_raw(R, rel: str):
    f = R.data / "enc" / rel
    if not f.exists():
        return None
    return gzip.decompress(decrypt_bytes(R.key, json.loads(f.read_text(encoding="utf-8"))))


def _chunks(S, sub: str, date: str) -> list:
    d = S.data / "enc" / sub / date
    return sorted(p for p in d.glob("[0-9]*.json")) if d.exists() else []


def read_ledger(D, date: str):
    """台帳の全行（連番のファイルを順に読む）。台帳が無ければ None"""
    files = _chunks(D, "ledger", date)
    if not files:
        return None
    ent = []
    for f in files:
        ent += D.read(f"ledger/{date}/{f.name}", [])
    return ent


def read_fetchlog(D, date: str) -> dict:
    ev, notes = [], []
    for f in _chunks(D, "fetchlog", date):
        c = D.read(f"fetchlog/{date}/{f.name}", {})
        ev += c.get("events", []); notes += c.get("notes", [])
    return {"events": ev, "notes": notes}


def head(D, date: str) -> dict:
    e = read_ledger(D, date) or []
    return {"date": date, "n": len(e), "head": e[-1]["h"] if e else ""}


def flush(D, R, date: str, cl, live, notes=None, save_raw=True, now=None, out=print) -> dict:
    """この回の取得（cl.events・cl.pages）を保存し、台帳に追記する。
    D: data ブランチの Store、R: 元データ用の Store（無ければ None。そのときはハッシュだけ台帳に残す）。"""
    now = now or dt.datetime.now(JST)
    events, pages, notes = list(getattr(cl, "events", [])), list(getattr(cl, "pages", [])), list(notes or [])
    hd = D.read(f"ledger/{date}/head.json", None)
    files = _chunks(D, "ledger", date)
    if files and (hd is None or hd.get("n") is None):   # head.json だけ無い・壊れた：連番のファイルから数え直す
        e = read_ledger(D, date); hd = {"n": len(e), "head": e[-1]["h"] if e else ""}
    n0 = (hd or {}).get("n", 0) if files else 0; prev = (hd or {}).get("head", "") if files else ""; new = []

    def add(e):
        nonlocal prev
        e["i"] = n0 + len(new); e["prev"] = prev; e["h"] = _link(prev, e); prev = e["h"]; new.append(e)

    def save_log():   # 取得の記録（成功・失敗・やり直し・取れなかった時点）。この回の分だけを新しいファイルに
        if events or notes:
            k = len(_chunks(D, "fetchlog", date))
            _write(D, f"fetchlog/{date}/{k:05d}.json", {"schema": SCHEMA, "events": events, "notes": notes})

    sched = schedule_of(live)
    if n0 == 0 and sched:   # 台帳の最初の1行は予定レースの一覧
        add({"type": "schedule", "t": now.isoformat(timespec="seconds"), "loaded_at": (live or {}).get("loaded_at"), "races": sched,
             "sha256": hashlib.sha256(_canon(sched)).hexdigest()})
        out(f"ANCHOR-SCHEDULE {date} races={len(sched)} sha={new[0]['sha256']} " + " ".join(f"{rid}@{post}" for rid, post in sched))
    if n0 == 0 and not new:
        # 予定が読めていない（開催なし・取得失敗）。台帳は作らない。開催の無い日に毎回書き込まないよう、失敗があったときだけ記録を残す
        events[:] = [e for e in events if not e.get("ok")]   # 成功したアクセスは台帳に載らないので、記録にも入れない（件数の照合を狂わせない）
        if notes or events:
            save_log()
        return {"n": 0, "head": "", "added": 0}
    for pg in pages:
        raw = pg["raw"]; k = kind_of(pg["cname"]); sha = hashlib.sha256(raw).hexdigest()
        rel = f"raw/{date}/{sha[:16]}_{k}.json" if (R is not None and save_raw) else None
        if rel:
            try:
                if not (R.data / "enc" / rel).exists():
                    write_raw(R, rel, raw)
            except Exception as e:  # noqa: BLE001  元データが書けなくても、ハッシュは台帳に残す
                notes.append({"t": now.isoformat(timespec="seconds"), "type": "raw_write_failed", "err": type(e).__name__}); rel = None
        add({"type": "page", "t": pg["t"], "done": pg.get("done"), "path": pg["path"], "cname": pg["cname"], "kind": k, "rid": rid_of(pg["cname"]),
             "bytes": len(raw), "sha256": sha, "file": rel})
    save_log()   # 取得の記録を先に書く：このあと台帳が書けなかった回は、記録の成功回数と台帳の行数の食い違いとして後で分かる
    if new:
        _write(D, f"ledger/{date}/{len(files):05d}.json", new)
        _write(D, f"ledger/{date}/head.json", {"schema": SCHEMA, "date": date, "n": n0 + len(new), "head": prev})
    return {"n": n0 + len(new), "head": prev, "added": len(new)}


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ANCHOR_RE = re.compile(r"ANCHOR (\d{8}) n=(\d+) head=([0-9a-f]{64})")
SNAP_RE = re.compile(r"ANCHOR-SNAP (\d{8}) n=(\d+) head=([0-9a-f]{64})")
SCHED_RE = re.compile(r"ANCHOR-SCHEDULE (\d{8}) races=(\d+) sha=([0-9a-f]{64})((?: \S+@\S+)*)")


def parse_anchors(text: str, date: str) -> dict:
    """実行ログなどの文字から、その開催日の控えを取り出す（色の制御文字は外す）"""
    text = _ANSI.sub("", text)
    a = sorted({(int(n), h) for d, n, h in ANCHOR_RE.findall(text) if d == date})
    sn = sorted({(int(n), h) for d, n, h in SNAP_RE.findall(text) if d == date})
    s = sorted({(int(n), h, tuple(x.split("@")[0] for x in rest.split())) for d, n, h, rest in SCHED_RE.findall(text) if d == date})
    return {"anchors": a, "snap": sn, "schedules": s}


def verify(D, R, date: str, anchors: dict | None = None, check_raw=True) -> list:
    """食い違いの一覧（空なら問題なし）。
    台帳だけで分かるもの：途中の書き換え・並べ替え・途中の削除、元データの書き換え・削除、台帳に無い元データ、取得の記録との件数の食い違い。
    外の控え（anchors = parse_anchors の結果）と照合して分かるもの：末尾の削除、全部の削除、連鎖ごとの計算し直し、予定の差し替え。
    控えが無い・元データのフォルダが無いときは、その照合はできない（呼ぶ側で「判定できない」として扱うこと。ここでは問題なしと言わない）。"""
    bad = []; ent = read_ledger(D, date)
    an = (anchors or {}).get("anchors") or []; scs = (anchors or {}).get("schedules") or []
    if ent is None:
        if an or scs:
            bad.append(f"台帳が無い（外の控えには {max([n for n, _ in an], default=0)} 行まである）：全部の削除")
        return bad
    prev = ""; listed = set()
    for i, e in enumerate(ent):
        if e.get("i") != i or e.get("prev") != prev or _link(prev, e) != e.get("h"):
            bad.append(f"台帳の{i}行目：連鎖が切れている（書き換え・並べ替え・途中の削除）")
        prev = e.get("h", "")
        if e.get("type") == "schedule" and hashlib.sha256(_canon(e.get("races"))).hexdigest() != e.get("sha256"):
            bad.append("予定レースの一覧が書き換えられている")
        if e.get("type") == "page" and e.get("file"):
            listed.add(e["file"])
            if check_raw and R is not None:
                try:
                    raw = read_raw(R, e["file"])
                except Exception:  # noqa: BLE001
                    raw = b""
                if raw is None:
                    bad.append(f"台帳の{i}行目：元データのファイルが無い")
                elif hashlib.sha256(raw).hexdigest() != e["sha256"]:
                    bad.append(f"台帳の{i}行目：元データが書き換えられている")
    hd = D.read(f"ledger/{date}/head.json", None)
    if hd is None or hd.get("n") != len(ent) or hd.get("head") != prev:
        bad.append("head.json が台帳と合わない")
    if check_raw and R is not None:
        d = R.data / "enc" / "raw" / date
        extra = [x for x in (sorted(f"raw/{date}/{f.name}" for f in d.glob("*.json")) if d.exists() else []) if x not in listed]
        if extra:
            bad.append(f"台帳に無い元データが {len(extra)} 個ある")
    fl = read_fetchlog(D, date); n_ok = sum(1 for e in fl["events"] if e.get("ok")); n_pg = sum(1 for e in ent if e.get("type") == "page")
    if n_ok != n_pg:
        bad.append(f"取得の記録の成功 {n_ok} 回と、台帳のページ {n_pg} 行が合わない（保存の失敗で抜けた回・予定が読める前に取れたページ・記録の削除）")
    for n, h in an:
        if n > len(ent):
            bad.append(f"外の控えは {n} 行まであるのに、台帳は {len(ent)} 行：末尾の削除")
        elif n >= 1 and ent[n - 1]["h"] != h:
            bad.append(f"外の控えの {n} 行目のハッシュが台帳と合わない：書き換えて計算し直した")
    first = ent[0] if ent else {}
    for n_r, sha, rids in scs:
        if first.get("type") != "schedule" or first.get("sha256") != sha:
            bad.append("予定レースの一覧が外の控えと合わない（控えが複数あれば、そのどれかと違う）")
            break
    return bad


def verify_snap_anchors(D, date: str, snap_anchors: list) -> list:
    """予測時点の記録の連鎖を、外の控え（ANCHOR-SNAP）全部と照合する"""
    bad = []; chain = D.read(f"snap/{date}/chain.json", None); ent = (chain or {}).get("entries", [])
    for n, h in snap_anchors:
        if n > len(ent):
            bad.append(f"予測時点の記録：外の控えは {n} 件まであるのに、連鎖は {len(ent)} 件（末尾・全部の削除）")
        elif n >= 1 and ent[n - 1]["link"] != h:
            bad.append(f"予測時点の記録：外の控えの {n} 件目のハッシュが連鎖と合わない（書き換えて計算し直した）")
    return bad


def coverage(live: dict, ex_live: dict, tf_marks, ex_marks) -> dict:
    """予定の各レースについて、どの時点が取れたか・取れなかったか（数えるだけ。埋めない）"""
    out = {"races": len((live or {}).get("races", {})), "tf": {}, "ex": {}}
    for m in tf_marks:
        out["tf"][str(m)] = sum(1 for r in live["races"].values() if (r.get("tf") or {}).get(str(m)))
    for m in ex_marks:
        out["ex"][str(m)] = sum(1 for rid in live["races"] if ((ex_live or {}).get("races", {}).get(rid) or {}).get(str(m)))
    return out


def print_anchors(data_dir: str, date: str | None = None, out=print) -> None:
    """保存（push）が成功した直後にワークフローから呼ぶ：その開催日の台帳と予測時点の記録の、行数と先頭ハッシュを実行ログに出す"""
    from store import Store
    D = Store(Path(data_dir)); date = date or dt.datetime.now(JST).strftime("%Y%m%d")
    h = head(D, date)
    if h["n"]:
        out(f"ANCHOR {date} n={h['n']} head={h['head']}")
    ch = D.read(f"snap/{date}/chain.json", None)
    if ch and ch.get("entries"):
        out(f"ANCHOR-SNAP {date} n={len(ch['entries'])} head={ch['entries'][-1]['link']}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "anchor":
        try:
            print_anchors(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        except Exception as e:  # noqa: BLE001  控えが出せなくても取得は続ける
            print("控えを出せず", type(e).__name__)
