"""data ブランチへの保存。中身はすべて暗号化してから置く。

- enc/  : 合言葉（APP_PASS）で暗号化。アプリと GitHub Actions が読む。
- dev/  : keys/dev_pub.txt の公開鍵で封をした控え。開発中に Claude が中身を確かめるためのもの。
          秘密鍵は Claude の作業環境にだけあり、リポジトリには置かない。不要になったら dev/ ごと消す。
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
from pathlib import Path

from crypt import _pass, data_key, decrypt_bytes, encrypt_bytes, seal

ROOT = Path(__file__).resolve().parent.parent
DEV_PUB = ROOT / "keys" / "dev_pub.txt"


class Store:
    ATOMIC = False   # True：一時ファイルを経て書く。発走前データの保存の設定（config/collect.json の "prerace": true）があるときだけ（取得も予想も）。設定なしは従来どおり

    def __init__(self, data: Path):
        self.data = Path(data)
        self.key = data_key(_pass())  # APP_PASS が無ければここで止まる
        self.dev = DEV_PUB.read_text().strip() if DEV_PUB.exists() and os.environ.get("KEIYOMI_DEV", "1") == "1" else None

    def read(self, rel: str, default=None):
        f = self.data / "enc" / rel
        if not f.exists():
            return default
        raw = decrypt_bytes(self.key, json.loads(f.read_text(encoding="utf-8")))
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return json.loads(raw)

    def write(self, rel: str, obj, gz: bool = False) -> None:
        raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if gz:
            raw = gzip.compress(raw, 9)
        f = self.data / "enc" / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        if Store.ATOMIC:   # 一時ファイルに書いてから名前を付け替える（強制終了で書きかけのファイルを残さない）。発走前データの保存の設定があるときだけ（第6回指示書 第3項）
            tmp = f.with_name(f.name + ".tmp")
            try:
                tmp.write_text(json.dumps(encrypt_bytes(self.key, raw)), encoding="utf-8"); os.replace(tmp, f)
            finally:
                if tmp.exists():
                    tmp.unlink()
        else:
            f.write_text(json.dumps(encrypt_bytes(self.key, raw)), encoding="utf-8")
        if self.dev:
            g = self.data / "dev" / rel
            g.parent.mkdir(parents=True, exist_ok=True)
            g.write_text(json.dumps(seal(self.dev, raw)), encoding="utf-8")


def _atomic_from_config() -> bool:
    try:
        c = json.loads((Path(__file__).resolve().parent.parent / "config" / "collect.json").read_text(encoding="utf-8"))
        return isinstance(c, dict) and c.get("prerace") is True
    except Exception:  # noqa: BLE001  無い・読めない・形が違う：従来どおり
        return False


Store.ATOMIC = _atomic_from_config()


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARKED = ("ANCHOR", "::", "##[")


class _AnchorGuard:
    """設定ありのときの標準出力・標準エラーの見張り（第18回の監査 指摘2）。
    行の始めに「ANCHOR」で始まる文字が来たら、控えの出し方（emit_anchor）でない限り「・」を前に付ける。
    data から読んだ文字（レースID など）に改行と偽の控えを入れて、実行ログに控えの行を作らせない。中身は変えずに前に1文字足すだけ"""
    _BR = ("\r\n", "\r", "\n")

    def __init__(self, s):
        self._s = s; self._bol = True; self._dirty = False   # _bol：行の始めの印の判定用（空白だけなら続く）、_dirty：その行に何か書いたか（空白も含む）

    def write(self, x):
        if not isinstance(x, str):
            return self._s.write(x)
        out = []
        for part in re.split(r"(\r\n|\r|\n)", x):
            if part in self._BR:
                out.append(part); self._bol = True; self._dirty = False; continue
            if part:   # 制御文字（NUL など）は見える形に替える（控えを集める grep にログを捨てさせない。第19回の監査 指摘3）
                part = _CTRL.sub(lambda m_: "\\x%02x" % ord(m_.group()), part)
            if part:   # 行の途中の旧形式のコマンド（##[）も崩す（第20回の監査 指摘4）
                part = part.replace("##[", "##・[")
            st_ = part.lstrip()
            if part and self._bol and st_ and (st_.startswith(_MARKED) or any(m_.startswith(st_) for m_ in _MARKED)):   # 控え・ワークフローのコマンド（::）・ログの印（##[）の形の行。書き込みが分かれて途中で切れた形（ANC・: など）も（第19回・第20回の監査）
                part = "・" + part
            if st_:   # 空白だけの断片では、行の始めの状態を消さない
                self._bol = False
            if part:
                self._dirty = True
            out.append(part)
        return self._s.write("".join(out))

    def write_anchor(self, line: str):
        if self._dirty:   # 空白だけを書いた行でも改行してから出す（この見張りを通る文字の書き込みについて、控えの行は行の始めから。\r で終わる書き込み・標準エラーの書きかけ・buffer への直接の書き込みは見ない。今のコードにその書き方は無い。第21回・第22回の監査）
            self._s.write("\n")
        self._s.write(line + "\n"); self._s.flush(); self._bol = True; self._dirty = False

    def __getattr__(self, n):
        return getattr(self._s, n)


def emit_anchor(line: str) -> None:
    """控えの行を実行ログに出す（見張りがあれば通す）。控えの行は改行を含まない"""
    line = _CTRL.sub(" ", str(line).replace("\r", " ").replace("\n", " "))
    w = getattr(sys.stdout, "write_anchor", None)
    if w:
        w(line)
    else:
        print(line, flush=True)


if Store.ATOMIC and os.environ.get("KEIYOMI_NO_GUARD") != "1":
    sys.stdout = _AnchorGuard(sys.stdout); sys.stderr = _AnchorGuard(sys.stderr)
