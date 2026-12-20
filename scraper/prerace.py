"""発走前データの保存の土台：取得の記録・元の取得データ・連鎖（台帳）・外への控え。

daily.py が1回動くたびに、最後に flush() を呼ぶ。失敗しても取得・予想・通知の本体は止めない（呼ぶ側で try/except）。

残すもの（どれも追記だけ。連番は「いまある最後の番号＋1」で、既にあるファイルは書き直さない）
- 取得の記録   data ブランチ enc/fetchlog/<開催日>/<連番>.json
    JRA への1回のアクセスごとに、時刻・ページの種類・何回目の試行か・応答の状態・大きさ・成否・かかった時間。
    取れなかった時点（遅れて飛ばした分前）と、取得に失敗した処理も notes として残す。
- 元の取得データ raw-<開催日> ブランチ enc/raw/<開催日>/<ハッシュの先頭16桁>_<種類>.json
    取得できたページのバイト列そのまま（gzip して暗号化）。読み取り結果はここから作り直せる。名前は中身のハッシュで決まる。
- 台帳（連鎖）  data ブランチ enc/ledger/<開催日>/<連番>.json
    予定レースの一覧（最初の1行）と、取得した全ページのハッシュ・大きさ・取得時刻を、前の行までのハッシュとつないで追記する。
    1回の実行で増えた行だけを、新しい連番のファイルに書く。行数と先頭ハッシュは、毎回この連番のファイルを全部読んで数える（別の控えのファイルは持たない）。
- 外への控え   公開の実行ログに出す行。data ブランチの外にあるので、末尾の削除・全部の削除・「書き換えて連鎖ごと計算し直す」改変を、
    控えとの照合で検知できる。出すのはハッシュ・件数・レースID・発走時刻だけ（オッズや予想は出さない）。
    ANCHOR-SCHEDULE … 予定レースの一覧（台帳の最初の行）
    ANCHOR / ANCHOR-SNAP … 台帳／予測時点の記録の行数と先頭ハッシュ
    どれも、data ブランチへの保存（push）が成功した直後に、ワークフローが `python scraper/prerace.py anchor` で出す（保存されていない状態の控えは出さない）。

時刻の意味：t は要求を出す直前、done は応答を受け取った直後の、実行機の時計（JRA 側の時刻や第三者の時刻証明ではない）。
取れなかった情報・時刻は埋めない。あとから取れた値で上書きしない。
"""
from __future__ import annotations

import datetime as dt
import gzip
import hashlib
import json
import os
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


def _put(f: Path, text: str) -> None:
    """一時ファイルに書いてから名前を付け替える（途中まで書けて壊れたファイルを残さない）"""
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8"); os.replace(tmp, f)
    finally:
        if tmp.exists():   # 書けなかったときに一時ファイルを残さない
            tmp.unlink()


def _write(S, rel: str, obj) -> None:
    """暗号化して書く（開発用の控え dev/ は作らない。data を重くしないため）"""
    _put(S.data / "enc" / rel, json.dumps(encrypt_bytes(S.key, gzip.compress(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6))))


def write_raw(R, rel: str, raw: bytes) -> None:
    _put(R.data / "enc" / rel, json.dumps(encrypt_bytes(R.key, gzip.compress(raw, 6))))


def read_raw(R, rel: str):
    f = R.data / "enc" / rel
    if not f.exists():
        return None
    return gzip.decompress(decrypt_bytes(R.key, json.loads(f.read_text(encoding="utf-8"))))


def _chunks(S, sub: str, date: str) -> list:
    d = S.data / "enc" / sub / date
    return sorted(p for p in d.glob("*.json") if re.fullmatch(r"[0-9]{5}", p.stem)) if d.exists() else []   # 連番（半角数字5桁）のファイルだけ。\\d だと全角数字も合うので使わない


def _next_no(files) -> int:
    """次の連番＝いまある最後の番号＋1（途中のファイルが抜けていても、既にあるファイルは上書きしない）"""
    return (max(int(f.stem) for f in files) + 1) if files else 0


def read_ledger(D, date: str, problems: list | None = None):
    """台帳の全行（連番のファイルを順に読む）。台帳が無ければ None。読めないファイルは飛ばし、problems に名前を入れる"""
    files = _chunks(D, "ledger", date)
    if not files:
        return None
    ent = []
    for f in files:
        try:
            c = D.read(f"ledger/{date}/{f.name}", None)
            assert isinstance(c, list) and all(isinstance(e, dict) for e in c)
            ent += c
        except Exception:  # noqa: BLE001
            if problems is not None: problems.append(f.name)
    return ent


def read_fetchlog(D, date: str, problems: list | None = None) -> dict:
    ev, notes = [], []
    for f in _chunks(D, "fetchlog", date):
        try:
            c = D.read(f"fetchlog/{date}/{f.name}", {})
            ev += c.get("events", []); notes += c.get("notes", [])
        except Exception:  # noqa: BLE001
            if problems is not None: problems.append(f.name)
    return {"events": ev, "notes": notes}


def head(D, date: str) -> dict:
    e = read_ledger(D, date) or []
    return {"date": date, "n": len(e), "head": e[-1].get("h", "") if e else ""}


def flush(D, R, date: str, cl, live, notes=None, save_raw=True, now=None, out=print, extra_only=False, run_start=None) -> dict:
    """この回の取得（cl.events・cl.pages）を保存し、台帳に追記する。
    D: data ブランチの Store、R: 元データ用の Store（無ければ None。そのときはハッシュだけ台帳に残す）。"""
    now = now or dt.datetime.now(JST)
    events, pages, notes = list(getattr(cl, "events", [])), list(getattr(cl, "pages", [])), list(notes or [])
    files = _chunks(D, "ledger", date); cur = read_ledger(D, date) or []
    n0 = len(cur); prev = cur[-1].get("h", "") if cur else ""; new = []

    def add(e):
        nonlocal prev
        e["i"] = n0 + len(new); e["prev"] = prev; e["h"] = _link(prev, e); prev = e["h"]; new.append(e)

    def save_log(name=None):   # 取得の記録（成功・失敗・やり直し・取れなかった時点）。この回の分だけを新しいファイルに（name があればそのファイルに書き直す）。書いたファイル名と中身を返す
        if events or notes:
            name = name or f"{_next_no(_chunks(D, 'fetchlog', date)):05d}.json"; obj = {"schema": SCHEMA, "events": list(events), "notes": list(notes)}   # 写しを残す（後で notes に足しても、書いた中身とハッシュが合う）
            _write(D, f"fetchlog/{date}/{name}", obj)
            return name, obj
        return None

    sched = schedule_of(live)
    if n0 == 0 and sched:   # 台帳の最初の1行は予定レースの一覧
        add({"type": "schedule", "t": now.isoformat(timespec="seconds"), "loaded_at": (live or {}).get("loaded_at"), "races": sched,
             "sha256": hashlib.sha256(_canon(sched)).hexdigest()})
        # 台帳ができる前に書かれた取得の記録（予定が読めない朝の失敗など）も、ここでハッシュを台帳に入れて守る（第12回の監査 問題2）
        for f in _chunks(D, "fetchlog", date):
            try:
                old = D.read(f"fetchlog/{date}/{f.name}", None)
            except Exception:  # noqa: BLE001
                old = None
            add({"type": "fetchlog", "file": f.name, "sha256": hashlib.sha256(_canon(old)).hexdigest() if old is not None else None,
                 "saved": now.isoformat(timespec="milliseconds"), "before_ledger": True})
    if n0 == 0 and not new:
        # 予定が読めていない（開催なし・取得失敗）。台帳は作らない。開催の無い日に毎回書き込まないよう、失敗があったときだけ記録を残す
        events[:] = [e for e in events if not e.get("ok")]   # 成功したアクセスは台帳に載らないので、記録にも入れない（件数の照合を狂わせない）
        if notes or events:
            lg0 = save_log()
            if lg0:   # 台帳ができる前の記録のハッシュを、その回の実行ログにも出す（保存の後の控えを待たない。第16回の監査 問題3）
                _emit(f"ANCHOR-PRE {date} file={lg0[0]} sha={hashlib.sha256(_canon(lg0[1])).hexdigest()} src=run")   # 取得の回が出す控え（保存の前）。保存の後の控えと分けて読む（第18回の監査 指摘4）
        return {"n": 0, "head": "", "added": 0}
    # 元データを書く前に、この回の取得の記録を先に書いておく（元データを書いている途中で強制終了されても、書きかけの元データの数の上限が記録に残る。第14回の監査 問題1）。
    # 元データを書き終えたら、同じファイルに書き直す（元データの書き込みの失敗の記録を足すため）。台帳に入るのは書き直した後のハッシュ
    pre = None
    if R is not None and save_raw and pages:
        try:
            pre = save_log()
        except Exception:  # noqa: BLE001  先の書き込みに失敗しても、後で書く
            pre = None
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
             "bytes": len(raw), "sha256": sha, "file": rel, "saved": now.isoformat(timespec="milliseconds")})   # t：要求を出した時刻、done：受け取った時刻、saved：台帳に書いた時刻
    # 取得の記録を先に書く。片方が書けなくても、もう片方は書く（どちらかに残れば、成功回数と台帳の行数の食い違いとして後で分かる）
    err = None
    try:
        lg = save_log(pre[0] if pre else None)
        if lg:   # 取得の記録のファイルのハッシュも台帳に入れる（記録の行を足す・消す改変を台帳の連鎖で見つける。第11回の監査）
            add({"type": "fetchlog", "file": lg[0], "sha256": hashlib.sha256(_canon(lg[1])).hexdigest(), "saved": now.isoformat(timespec="milliseconds"), **({"extra_only": True, "run_start": run_start} if extra_only else {})})
    except Exception as e:  # noqa: BLE001
        err = e
        if pre:   # 書き直しだけ失敗した：先に書いたファイル（名前の付け替えで書くので壊れていない）を台帳に入れ、書き直しで足すはずだった記録（原因）は台帳の行に残す（第6回指示書 第3項）
            lost = [n for n in notes if n not in pre[1]["notes"]]
            add({"type": "fetchlog", "file": pre[0], "sha256": hashlib.sha256(_canon(pre[1])).hexdigest(), "saved": now.isoformat(timespec="milliseconds"), **({"extra_only": True, "run_start": run_start} if extra_only else {}),
                 "rewrite_failed": type(e).__name__, "notes_not_written": lost})
            print("取得の記録の書き直しに失敗（先の記録を台帳に入れ、原因は台帳に残した）", type(e).__name__, len(lost))
            err = None
    if new:
        _write(D, f"ledger/{date}/{_next_no(files):05d}.json", new)
    if err is not None:
        raise err
    return {"n": n0 + len(new), "head": prev, "added": len(new)}


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ANCHOR_RE = re.compile(r"(?m)^ANCHOR (\d{8}) n=(\d+) head=([0-9a-f]{64})[ \t]*$")   # どの控えも、行の始めから終わりまでが控えの形の行だけ読む（第19回の監査 指摘6）
SNAP_RE = re.compile(r"(?m)^ANCHOR-SNAP (\d{8}) n=(\d+) head=([0-9a-f]{64})[ \t]*$")
SCHED_RE = re.compile(r"(?m)^ANCHOR-SCHEDULE (\d{8}) races=(\d+) sha=([0-9a-f]{64})((?: \S+@\S+)*)[ \t]*$")
# 追加の起動の控えと台帳の前の記録の控えは、行の始めから終わりまでが控えの形の行だけを読む（行の途中に作られた偽の控えを読まない。第18回の監査 指摘2）
EXTRA_RE = re.compile(r"(?m)^ANCHOR-EXTRA (\d{8}) start=(\S+)[ \t]*$")
DONE_RE = re.compile(r"(?m)^ANCHOR-EXTRA-DONE (\d{8}) start=(\S+)[ \t]*$")   # 追加の起動が後始末と印の片づけまで終えた控え（第18回の監査 指摘1）   # 追加の起動の始め（その起動の実行ログ。第17回の監査）
PRE_RE = re.compile(r"(?m)^ANCHOR-PRE (\d{8}) file=([0-9]{5}\.json) sha=([0-9a-f]{64})( src=run)?[ \t]*$")   # 台帳ができる前の取得の記録のファイル（第6回指示書 第3項）


_TSP = re.compile(r"^\d{4}-\d{2}-\d{2}T[0-9:.]+Z ")


def parse_anchors(text: str, date: str) -> dict:
    """実行ログなどの文字から、その開催日の控えを取り出す（色の制御文字は外す）"""
    text = _ANSI.sub("", text)
    text = "\n".join(_TSP.sub("", l.rstrip("\r")) for l in text.split("\n"))   # 行の始めの GitHub の時刻（あれば）だけを外す
    a = sorted({(int(n), h) for d, n, h in ANCHOR_RE.findall(text) if d == date})
    sn = sorted({(int(n), h) for d, n, h in SNAP_RE.findall(text) if d == date})
    s = sorted({(int(n), h, tuple(x.split("@")[0] for x in rest.split())) for d, n, h, rest in SCHED_RE.findall(text) if d == date})
    pre = {}; pre_run = {}; pre_post = {}
    for d, f, h, src in PRE_RE.findall(text):
        if d == date:
            pre.setdefault(f, set()).add(h); (pre_run if src else pre_post).setdefault(f, set()).add(h)
    extra = {x for d, x in EXTRA_RE.findall(text) if d == date}
    done = {x for d, x in DONE_RE.findall(text) if d == date}
    # その日の控えの行（ANCHOR… 日付 で始まる）なのに、どの形にも合わない行（data から来た文字で崩れた行など）。確認の道具は異常として出す（第20回の監査 指摘7）
    regs = (ANCHOR_RE, SNAP_RE, SCHED_RE, PRE_RE, EXTRA_RE, DONE_RE)
    bad_lines = [l for l in text.split("\n") if re.match(r"ANCHOR[-A-Z]* " + re.escape(date) + r"\b", l) and not any(r.match(l) for r in regs)]
    return {"malformed": bad_lines, "anchors": a, "snap": sn, "schedules": s, "pre": pre, "pre_run": pre_run, "pre_post": pre_post, "extra": extra, "extra_done": done}


def verify(D, R, date: str, anchors: dict | None = None, check_raw=True) -> list:
    """食い違いの一覧（空なら問題なし）。
    台帳だけで分かるもの：途中の書き換え・並べ替え・途中の削除、元データの書き換え・削除、台帳に無い元データ、取得の記録との件数の食い違い。
    外の控え（anchors = parse_anchors の結果）と照合して分かるもの：末尾の削除、全部の削除、連鎖ごとの計算し直し、予定の差し替え。
    控えが無い・元データのフォルダが無いときは、その照合はできない（呼ぶ側で「判定できない」として扱うこと。ここでは問題なしと言わない）。"""
    bad = []; unread = []; ent = read_ledger(D, date, unread)
    an = (anchors or {}).get("anchors") or []; scs = (anchors or {}).get("schedules") or []
    if ent is None:
        if an or scs:
            bad.append(f"台帳が無い（外の控えには {max([n for n, _ in an], default=0)} 行まである）：全部の削除")
        return bad
    if unread:
        bad.append(f"台帳のファイルが読めない：{', '.join(unread)}")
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
    nums = [int(f.stem) for f in _chunks(D, "ledger", date)]
    if nums != list(range(len(nums))):
        bad.append("台帳の連番のファイルに抜けがある")
    if check_raw and R is not None:
        d = R.data / "enc" / "raw" / date
        extra = [x for x in (sorted(f"raw/{date}/{f.name}" for f in d.glob("*.json")) if d.exists() else []) if x not in listed]
        if extra:
            bad.append(f"台帳に無い元データが {len(extra)} 個ある")
    # 取得の記録のファイルと、台帳にあるそのハッシュの照合（台帳ができる前の記録も、台帳を作ったときにハッシュを入れてある）
    fls = {e["file"]: e["sha256"] for e in ent if e.get("type") == "fetchlog"}
    if ent:
        for f in _chunks(D, "fetchlog", date):
            if f.name in fls:
                try:
                    obj = D.read(f"fetchlog/{date}/{f.name}", None)
                except Exception:  # noqa: BLE001
                    obj = None
                if obj is None or hashlib.sha256(_canon(obj)).hexdigest() != fls[f.name]:
                    bad.append(f"取得の記録 {f.name} が台帳のハッシュと合わない（記録の書き換え）")
            else:
                bad.append(f"取得の記録 {f.name} が台帳に無い（記録の追加。または書き込みの途中で強制終了された回）")
        have = {f.name for f in _chunks(D, "fetchlog", date)}
        for nm in fls:
            if nm not in have: bad.append(f"台帳にある取得の記録 {nm} が無い（記録の削除）")
    fl = read_fetchlog(D, date, unread2 := []); n_ok = sum(1 for e in fl["events"] if e.get("ok")); n_pg = sum(1 for e in ent if e.get("type") == "page")
    if n_ok != n_pg:
        bad.append(f"取得の記録の成功 {n_ok} 回と、台帳のページ {n_pg} 行が合わない（保存の失敗で抜けた回・予定が読める前に取れたページ・記録の削除）")
    if unread2:
        bad.append(f"取得の記録のファイルが読めない：{', '.join(unread2)}")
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


def _emit(line):
    try:
        from store import emit_anchor
    except Exception:  # noqa: BLE001
        emit_anchor = None
    (emit_anchor or (lambda l: print(l, flush=True)))(line)


def print_anchors(data_dir: str, date: str | None = None, out=None) -> None:
    """保存（push）が成功した直後にワークフローから呼ぶ：その開催日の台帳と予測時点の記録の、行数と先頭ハッシュを実行ログに出す"""
    from store import Store
    out = out or _emit
    D = Store(Path(data_dir)); date = date or dt.datetime.now(JST).strftime("%Y%m%d")
    e = read_ledger(D, date) or []
    if not e:   # 台帳がまだ無い（予定が読めない朝）：その間に書かれた取得の記録のファイルのハッシュを、外の控えとして実行ログに出す。台帳ができた後、台帳の行と照合する
        for f in _chunks(D, "fetchlog", date):
            try:
                out(f"ANCHOR-PRE {date} file={f.name} sha={hashlib.sha256(_canon(D.read(f'fetchlog/{date}/{f.name}', None))).hexdigest()}")
            except Exception:  # noqa: BLE001  読めないファイルは控えを出さない（台帳ができたとき、読めないことが記録される）
                pass
    if e and e[0].get("type") == "schedule":
        out(f"ANCHOR-SCHEDULE {date} races={len(e[0]['races'])} sha={e[0]['sha256']} " + " ".join(f"{rid}@{post}" for rid, post in e[0]["races"]))
    if e:
        out(f"ANCHOR {date} n={len(e)} head={e[-1].get('h', '')}")
    ch = D.read(f"snap/{date}/chain.json", None)
    if ch and ch.get("entries"):
        out(f"ANCHOR-SNAP {date} n={len(ch['entries'])} head={ch['entries'][-1]['link']}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "anchor":
        try:
            print_anchors(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
        except Exception as e:  # noqa: BLE001  控えが出せなくても取得は続ける
            print("控えを出せず", type(e).__name__)


def prerace_points(live: dict, ex_live: dict | None, date: str, ex_extra: dict | None = None) -> dict:
    """研究に使う「発走前の時点」だけを取り出す（第4回指示書 第2項：発走後に受信したデータは発走前の研究データに使わない）。
    外すもの：発走後の印（after_post）が付いた時点、印が無く受け取った時刻（at）が発走予定時刻以後の時点、残り分数が0以下の時点、
    前日の取得以外で名前が数字でない時点。確定オッズ（results・exotic・pairs）はここには入らない（別のファイル）。
    戻り値：{"tf": {rid: {時点: 値}}, "ex": {rid: {時点: 値}}, "dropped": [(rid, 種類, 時点, 理由)]}"""
    out = {"tf": {}, "ex": {}, "dropped": []}

    def post_of(r):
        return dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST) if r.get("post") else None

    def keep(rid, kind, m, v, post):
        if not v: return False
        if not (str(m).isdigit() or m == "前日"): out["dropped"].append((rid, kind, m, "名前が時点でない")); return False
        if v.get("after_post"): out["dropped"].append((rid, kind, m, "発走後に受信")); return False
        if not isinstance(v.get("mins"), (int, float)) or v["mins"] <= 0: out["dropped"].append((rid, kind, m, "残り分数が0以下")); return False
        try:
            at = dt.datetime.fromisoformat(v["at"])
        except Exception:  # noqa: BLE001
            out["dropped"].append((rid, kind, m, "受け取った時刻が読めない")); return False
        if post is None or at >= post: out["dropped"].append((rid, kind, m, "受け取った時刻が発走予定以後・発走予定が無い")); return False
        return True
    for rid, r in (live or {}).get("races", {}).items():
        post = post_of(r)
        for m, v in (r.get("tf") or {}).items():
            if keep(rid, "単複", m, v, post): out["tf"].setdefault(rid, {})[m] = v
    merged = {}
    for src in (ex_live, ex_extra):   # 追加の時点（odds/extra）も合わせて調べる
        for rid, v in ((src or {}).get("races") or {}).items():
            merged.setdefault(rid, {}).update(v)
    for rid, v in merged.items():
        post = post_of(((live or {}).get("races") or {}).get(rid) or {})
        for m, x in v.items():
            if keep(rid, "3連系", m, x, post): out["ex"].setdefault(rid, {})[m] = x
    return out
