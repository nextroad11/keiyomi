"""NEXUS 用の問い合わせ口（読み取り専用）。

- GET /nexus/v1/status, /predictions, /results, /meta だけ。購入・投票・送金の口はない。
- 認証は Authorization: Bearer <NEXUS_LINK_TOKEN>。トークンは環境変数だけに置く。
- データは data ブランチの enc/（APP_PASS で暗号化）を読んで、その場で復号する。
- 予想は「発走5分前に確定した買い目（paper）」だけを返す。確定後は書き換えない。

起動: NEXUS_LINK_TOKEN=... APP_PASS=... PORT=8080 python nexus/app.py
"""
from __future__ import annotations

import hmac
import json
import os
import re
import sys
import time
from datetime import date as _date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from versions import VERSIONS, version_for  # noqa: E402

APP = "競読みAI"
VERSION = "1.0.0"
JST = timezone(timedelta(hours=9))
MAX_BYTES = 1_000_000
MAX_RANGE_DAYS = 62

DISCLAIMER = ("予想は参考情報です。的中や利益を保証するものではありません。"
              "馬券の購入はご自身の判断と責任で、無理のない範囲で行ってください。")

BET = {  # paper のキー → (券種の名前, 並びを区別するか, 結果の払戻のキー)
    "trio": ("3連複", False, "trio_pay"),
    "tri": ("3連単", True, "tri_pay"),
    "ana": ("3連単（大穴）", True, "tri_pay"),
}
FACTORS = {
    "trio": ["単勝オッズ（市場の見方）", "AIの能力評価（過去の成績・騎手など）", "期待値（確率×オッズ）"],
    "tri": ["単勝オッズ（市場の見方）", "AIの能力評価（過去の成績・騎手など）", "着順ごとの重み", "期待値（確率×オッズ）"],
    "ana": ["単勝オッズ（市場の見方）", "AIの能力評価（過去の成績・騎手など）", "人気薄の1着", "期待値（確率×オッズ）"],
}
VENUES = ["札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_date(s: str | None, name: str) -> _date:
    if not s or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ApiError(400, "bad_request", f"{name} は YYYY-MM-DD の形で指定してください")
    try:
        return _date.fromisoformat(s)
    except ValueError:
        raise ApiError(400, "bad_request", f"{name} の日付が正しくありません") from None


def _ymd(d: _date) -> str:
    return d.strftime("%Y%m%d")


def _start_utc(ymd: str, post: str) -> datetime:
    h, m = (int(x) for x in post.split(":"))
    return datetime(int(ymd[:4]), int(ymd[4:6]), int(ymd[6:]), h, m, tzinfo=JST)


def _hit(combo: str, top3: list, ordered: bool) -> bool:
    nums = [int(x) for x in re.split(r"[→\-]", combo) if x]
    if len(top3) < 3 or len(nums) != 3:
        return False
    return nums == list(top3[:3]) if ordered else sorted(nums) == sorted(top3[:3])


# ---------------- 中身 ----------------

class Api:
    """source は .read(rel) で enc/ 以下の JSON（復号済み）を返すもの。無ければ None。"""

    def __init__(self, source, token: str | None, now=None):
        self.src = source
        self.token = token or ""
        self.now = now or (lambda: datetime.now(timezone.utc))

    def _auth(self, header: str | None):
        if not self.token:
            raise ApiError(401, "unauthorized", "認証できません（サーバー側のトークンが未設定です）")
        m = re.fullmatch(r"Bearer (\S+)", (header or "").strip())
        if not m or not hmac.compare_digest(m.group(1).encode(), self.token.encode()):
            raise ApiError(401, "unauthorized", "トークンが無いか、違います")

    def handle(self, method: str, raw_path: str, auth: str | None):
        try:
            self._auth(auth)
            if method != "GET":
                raise ApiError(405, "method_not_allowed", "GET だけ使えます")
            u = urlparse(raw_path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            path = u.path.rstrip("/")
            if path == "/nexus/v1/status":
                body = self.status()
            elif path == "/nexus/v1/predictions":
                body = self.predictions(_parse_date(q.get("date"), "date"))
            elif path == "/nexus/v1/results":
                f, t = _parse_date(q.get("from"), "from"), _parse_date(q.get("to"), "to")
                if t < f:
                    raise ApiError(400, "bad_request", "to は from 以降の日付にしてください")
                if (t - f).days + 1 > MAX_RANGE_DAYS:
                    raise ApiError(400, "bad_request", f"期間は {MAX_RANGE_DAYS} 日以内にしてください")
                body = self.results(f, t)
            elif path == "/nexus/v1/meta":
                body = self.meta()
            else:
                raise ApiError(404, "not_found", "その口はありません")
            data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            if len(data) > MAX_BYTES:
                raise ApiError(413, "too_large", "返す量が1MBを超えます。期間を短くしてください")
            return 200, data
        except ApiError as e:
            return e.status, _err(e.code, e.message)
        except Exception:  # 中身（トークンなど）は出さない
            return 500, _err("internal", "サーバーの中で問題が起きました")

    # --- 個別の口 ---

    def status(self):
        try:
            idx = self.src.read("pred/index.json")
        except Exception:
            idx = None
        if not idx or not idx.get("dates"):
            return {"app": APP, "version": VERSION, "status": "down", "updated_at": None}
        last = max(idx["dates"])
        pred = self.src.read(f"pred/{last}.json") or {}
        stamps = []
        for r in (pred.get("races") or {}).values():
            for k in ("odds_at", "ex_at"):
                if r.get(k):
                    stamps.append(datetime.fromisoformat(r[k]))
        updated = max(stamps) if stamps else None
        st = "ok"
        now = self.now()
        nj = now.astimezone(JST)
        # 開催日の 8:30〜16:40 に 15 分以上更新が無ければ degraded
        if last == nj.strftime("%Y%m%d") and (8, 30) <= (nj.hour, nj.minute) <= (16, 40):
            if updated is None or now - updated > timedelta(minutes=15):
                st = "degraded"
        return {"app": APP, "version": VERSION, "status": st,
                "updated_at": _iso(updated) if updated else None}

    def _frozen(self, ymd: str):
        """その日の確定済みの予想 [(rid, race, kind, picks, trained)]"""
        pred = self.src.read(f"pred/{ymd}.json")
        if not pred:
            return []
        out = []
        for rid, r in sorted((pred.get("races") or {}).items()):
            paper = r.get("paper")
            if not paper or not paper.get("at"):
                continue
            for kind in BET:
                picks = [x for x in paper.get(kind) or [] if x.get("y")]
                if picks:
                    out.append((rid, r, kind, picks, paper, pred.get("model")))
        return out

    def predictions(self, d: _date):
        ymd = _ymd(d)
        out = []
        for rid, r, kind, picks, paper, trained in self._frozen(ymd):
            name, _, _ = BET[kind]
            p_sum = sum(float(x.get("p") or 0) for x in picks)
            created = datetime.fromisoformat(paper["at"])
            start = _start_utc(ymd, r["post"])
            if created >= start:  # 発走前に作った予想だけ
                continue
            out.append({
                "id": f"keiyomi-{rid}-{kind}",
                "date": d.isoformat(),
                "venue": r.get("venue"),
                "race": int(r.get("rno")),
                "start_time": _iso(start),
                "bet_type": name,
                "picks": [x["c"] for x in picks],
                "confidence": max(0, min(100, round(p_sum * 100))),
                "factors": FACTORS[kind],
                "model_version": version_for(ymd, trained),
                "created_at": _iso(created),
                "note": (f"発走{int(paper.get('mins') or 5)}分前のオッズで確定した買い目（{len(picks)}点）。"
                         f"confidence は買い目のどれかが当たるとAIが見積もった確率（%）"),
                "disclaimer": DISCLAIMER,
            })
        return out

    def results(self, f: _date, t: _date):
        rec = (self.src.read("paper/records.json") or {}).get("races") or {}
        out = []
        d = f
        while d <= t:
            ymd = _ymd(d)
            for rid, r, kind, picks, paper, trained in self._frozen(ymd):
                e = rec.get(rid)
                if not e or not e.get("top3"):
                    continue  # 結果がまだ
                name, ordered, pay_key = BET[kind]
                top3 = [int(x) for x in e["top3"]]
                pay = e.get(pay_key)
                out.append({
                    "id": f"keiyomi-{rid}-{kind}",
                    "result": {"order": top3,
                               "winning_combination": ("→" if ordered else "-").join(map(str, top3))},
                    "hit": any(_hit(x["c"], top3, ordered) for x in picks),
                    "payout_per_100_yen": int(pay) if isinstance(pay, (int, float)) and pay > 0 else None,
                })
            d += timedelta(days=1)
        return out

    def meta(self):
        return {
            "app": APP,
            "version": VERSION,
            "sports": ["競馬（JRA 中央競馬）"],
            "venues": VENUES,
            "bet_types": ["3連複", "3連単"],
            "method": ("出走馬ごとに、市場の単勝オッズとAIの能力評価（過去の成績・騎手など）を組み合わせて"
                       "着順の確率を出し、3連複・3連単の各組の確率を計算する。発走5分前のオッズで"
                       "期待値（確率×オッズ）が1以上の組だけを買い目にする。条件に合う組が無いレースは見送る。"),
            "publish_timing": "発走5分前に確定（それより前の途中経過は返さない）",
            "model_versions": [{"from": f"{v[0][:4]}-{v[0][4:6]}-{v[0][6:]}", "version": v[1], "summary": v[2]}
                               for v in VERSIONS],
            "data_sources": ["JRA 公式サイト（出馬表・オッズ・結果）"],
            "disclaimer": DISCLAIMER,
        }


def _err(code: str, message: str) -> bytes:
    return json.dumps({"error": {"code": code, "message": message}}, ensure_ascii=False).encode("utf-8")


# ---------------- データの読み口 ----------------

class GitHubSource:
    """data ブランチの enc/ を raw.githubusercontent.com から読んで APP_PASS で復号する。60秒だけ覚えておく。"""

    def __init__(self, repo="nextroad11/keiyomi", branch="data", ttl=60, timeout=6):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scraper"))
        from crypt import _pass, data_key  # APP_PASS は環境変数から
        self.key = data_key(_pass())
        self.base = f"https://raw.githubusercontent.com/{repo}/{branch}/enc/"
        self.ttl, self.timeout, self.cache = ttl, timeout, {}

    def read(self, rel: str):
        import gzip
        import urllib.error
        import urllib.request
        from crypt import decrypt_bytes
        hit = self.cache.get(rel)
        if hit and time.time() - hit[0] < self.ttl:
            return hit[1]
        try:
            with urllib.request.urlopen(self.base + rel, timeout=self.timeout) as res:
                box = json.loads(res.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                self.cache[rel] = (time.time(), None)
                return None
            raise
        raw = decrypt_bytes(self.key, box)
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        obj = json.loads(raw)
        self.cache[rel] = (time.time(), obj)
        return obj


# ---------------- サーバー ----------------

def make_handler(api: Api):
    class H(BaseHTTPRequestHandler):
        timeout = 10  # 1回10秒まで

        def _send(self):
            status, body = api.handle(self.command, self.path, self.headers.get("Authorization"))
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _send

        def log_message(self, fmt, *args):  # パスと結果だけ出す（ヘッダー＝トークンや問い合わせの中身は出さない）
            sys.stderr.write(f"{self.command} {urlparse(self.path).path} {args[1] if len(args) > 1 else ''}\n")

    return H


def serve():
    api = Api(GitHubSource(), os.environ.get("NEXUS_LINK_TOKEN"))
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(api))
    print(f"NEXUS 口を {port} 番で開始")
    srv.serve_forever()


if __name__ == "__main__":
    serve()
