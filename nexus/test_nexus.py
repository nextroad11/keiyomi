"""NEXUS 用の問い合わせ口のテスト。  python -m unittest nexus/test_nexus.py -v"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import app as nx  # noqa: E402
import versions  # noqa: E402

TOKEN = "test-token-123"

PRED = {
    "date": "20261205", "model": "2026-11-30 20:40",
    "races": {
        "20261205-09-08": {  # 3連複と3連単の両方が確定済み
            "rid": "20261205-09-08", "post": "13:45", "venue": "阪神", "rno": 8,
            "odds_at": "2026-12-05T13:44:00+09:00", "ex_at": "2026-12-05T13:40:00+09:00",
            "paper": {"mins": 5.0, "at": "2026-12-05T13:40:00+09:00",
                      "trio": [{"c": "1-2-3", "p": 0.06, "o": 5.4, "y": 300}],
                      "tri": [{"c": "3→1→6", "p": 0.031, "o": 34.4, "y": 100},
                              {"c": "3→6→1", "p": 0.022, "o": 46.3, "y": 100}],
                      "ana": [], "others": {}}},
        "20261205-07-06": {  # 3連単だけ、外れ
            "rid": "20261205-07-06", "post": "12:30", "venue": "中京", "rno": 6,
            "paper": {"mins": 5.0, "at": "2026-12-05T12:25:00+09:00",
                      "trio": [], "tri": [{"c": "10→2→13", "p": 0.0134, "o": 76.2, "y": 100}]}},
        "20261205-06-01": {  # 見送り
            "rid": "20261205-06-01", "post": "09:50", "venue": "中山", "rno": 1,
            "paper": {"mins": 5.0, "at": "2026-12-05T09:45:00+09:00", "trio": [], "tri": []}},
        "20261205-06-02": {  # まだ確定していない（途中経過は返さない）
            "rid": "20261205-06-02", "post": "16:20", "venue": "中山", "rno": 2,
            "trio": [{"c": "4-5-6", "p": 0.02, "o": 60, "y": 100}]},
    },
}
REC = {"races": {
    "20261205-09-08": {"top3": [3, 2, 1], "trio_pay": 540, "tri_pay": 2250},
    "20261205-07-06": {"top3": [2, 10, 14], "trio_pay": 1260, "tri_pay": 6670},
}}


class FakeSource:
    def __init__(self, files):
        self.files = files

    def read(self, rel):
        return self.files.get(rel)


def make_api(files=None, token=TOKEN, now=None):
    files = files if files is not None else {
        "pred/index.json": {"dates": ["20261205"]}, "pred/20261205.json": PRED, "paper/records.json": REC}
    return nx.Api(FakeSource(files), token, now=now or (lambda: datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)))


def call(api, path, token=TOKEN, method="GET"):
    st, body = api.handle(method, path, f"Bearer {token}" if token is not None else None)
    return st, json.loads(body.decode("utf-8"))


def is_iso_utc(s):
    return isinstance(s, str) and s.endswith("Z") and datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ")


class AuthTest(unittest.TestCase):
    PATHS = ["/nexus/v1/status", "/nexus/v1/predictions?date=2026-12-05",
             "/nexus/v1/results?from=2026-12-05&to=2026-12-05", "/nexus/v1/meta"]

    def test_no_token_401(self):
        for p in self.PATHS:
            st, b = call(make_api(), p, token=None)
            self.assertEqual(st, 401, p)
            self.assertEqual(b["error"]["code"], "unauthorized")

    def test_wrong_token_401(self):
        for p in self.PATHS:
            st, b = call(make_api(), p, token="wrong")
            self.assertEqual(st, 401, p)
            self.assertIsInstance(b["error"]["message"], str)

    def test_server_token_unset_401(self):
        st, _ = call(make_api(token=""), "/nexus/v1/status", token="")
        self.assertEqual(st, 401)
        st, _ = call(make_api(token=None), "/nexus/v1/status", token="anything")
        self.assertEqual(st, 401)

    def test_not_bearer_401(self):
        st, _ = make_api().handle("GET", "/nexus/v1/meta", f"Basic {TOKEN}")
        self.assertEqual(st, 401)


class ReadOnlyTest(unittest.TestCase):
    def test_only_get(self):
        for m in ("POST", "PUT", "DELETE", "PATCH"):
            st, b = call(make_api(), "/nexus/v1/predictions?date=2026-12-05", method=m)
            self.assertEqual(st, 405)
            self.assertEqual(b["error"]["code"], "method_not_allowed")

    def test_unknown_path_404(self):
        for p in ("/nexus/v1/bets", "/nexus/v1/buy", "/"):
            st, b = call(make_api(), p)
            self.assertEqual(st, 404)


class EmptyTest(unittest.TestCase):
    def test_predictions_no_data_empty(self):
        st, b = call(make_api(), "/nexus/v1/predictions?date=2026-12-01")
        self.assertEqual((st, b), (200, []))

    def test_results_no_data_empty(self):
        st, b = call(make_api(), "/nexus/v1/results?from=2026-12-01&to=2026-12-03")
        self.assertEqual((st, b), (200, []))

    def test_empty_source(self):
        api = make_api(files={})
        self.assertEqual(call(api, "/nexus/v1/predictions?date=2026-12-05"), (200, []))
        self.assertEqual(call(api, "/nexus/v1/results?from=2026-12-05&to=2026-12-05"), (200, []))
        st, b = call(api, "/nexus/v1/status")
        self.assertEqual((st, b["status"]), (200, "down"))


class ShapeTest(unittest.TestCase):
    def test_status(self):
        st, b = call(make_api(), "/nexus/v1/status")
        self.assertEqual(st, 200)
        self.assertEqual(set(b), {"app", "version", "status", "updated_at"})
        self.assertIn(b["status"], ("ok", "degraded", "down"))
        self.assertTrue(is_iso_utc(b["updated_at"]))
        self.assertEqual(b["updated_at"], "2026-12-05T04:44:00Z")

    def test_status_degraded_when_stale(self):
        # 開催日 14:30（JST）に最後の更新が 13:44 → degraded
        api = make_api(now=lambda: datetime(2026, 12, 5, 5, 30, tzinfo=timezone.utc))
        self.assertEqual(call(api, "/nexus/v1/status")[1]["status"], "degraded")

    def test_predictions(self):
        st, b = call(make_api(), "/nexus/v1/predictions?date=2026-12-05")
        self.assertEqual(st, 200)
        self.assertEqual(len(b), 3)  # 阪神8R 3連複・3連単、中京6R 3連単（見送りと未確定は出さない）
        keys = {"id", "date", "venue", "race", "start_time", "bet_type", "picks", "confidence",
                "factors", "model_version", "created_at", "note", "disclaimer"}
        for x in b:
            self.assertEqual(set(x), keys)
            self.assertEqual(x["date"], "2026-12-05")
            self.assertIsInstance(x["race"], int)
            self.assertTrue(all(isinstance(c, str) for c in x["picks"]) and x["picks"])
            self.assertIsInstance(x["confidence"], int)
            self.assertTrue(0 <= x["confidence"] <= 100)
            self.assertTrue(all(isinstance(f, str) for f in x["factors"]))
            self.assertTrue(is_iso_utc(x["start_time"]) and is_iso_utc(x["created_at"]))
            self.assertLess(x["created_at"], x["start_time"])  # 発走前
            self.assertTrue(x["model_version"].startswith("v4+m20261130T2040"))
            for bad in ("必ず当たる", "必ず儲かる", "絶対", "保証します"):
                self.assertNotIn(bad, x["note"] + x["disclaimer"])
            self.assertIn("保証するものではありません", x["disclaimer"])
        h = {x["id"]: x for x in b}
        t = h["keiyomi-20261205-09-08-tri"]
        self.assertEqual(t["picks"], ["3→1→6", "3→6→1"])
        self.assertEqual(t["start_time"], "2026-12-05T04:45:00Z")
        self.assertEqual(t["created_at"], "2026-12-05T04:40:00Z")
        self.assertEqual(t["confidence"], 5)
        self.assertEqual(t["bet_type"], "3連単")
        self.assertEqual(h["keiyomi-20261205-09-08-trio"]["bet_type"], "3連複")

    def test_results(self):
        st, b = call(make_api(), "/nexus/v1/results?from=2026-12-05&to=2026-12-05")
        self.assertEqual(st, 200)
        self.assertEqual(len(b), 3)
        for x in b:
            self.assertEqual(set(x), {"id", "result", "hit", "payout_per_100_yen"})
            self.assertIsInstance(x["hit"], bool)
            self.assertTrue(x["payout_per_100_yen"] is None or isinstance(x["payout_per_100_yen"], int))
        h = {x["id"]: x for x in b}
        self.assertTrue(h["keiyomi-20261205-09-08-trio"]["hit"])  # 1-2-3 は 3-2-1 と同じ組
        self.assertEqual(h["keiyomi-20261205-09-08-trio"]["payout_per_100_yen"], 540)
        self.assertFalse(h["keiyomi-20261205-09-08-tri"]["hit"])  # 3→1→6 / 3→6→1 は 3→2→1 と違う
        self.assertEqual(h["keiyomi-20261205-09-08-tri"]["result"]["winning_combination"], "3→2→1")
        self.assertFalse(h["keiyomi-20261205-07-06-tri"]["hit"])

    def test_results_ids_match_predictions(self):
        p = {x["id"] for x in call(make_api(), "/nexus/v1/predictions?date=2026-12-05")[1]}
        r = {x["id"] for x in call(make_api(), "/nexus/v1/results?from=2026-12-05&to=2026-12-05")[1]}
        self.assertTrue(r <= p)

    def test_meta(self):
        st, b = call(make_api(), "/nexus/v1/meta")
        self.assertEqual(st, 200)
        for k in ("sports", "venues", "method", "data_sources"):
            self.assertIn(k, b)
        self.assertIn("中山", b["venues"])
        self.assertTrue(b["data_sources"])

    def test_bad_dates_400(self):
        for p in ("/nexus/v1/predictions", "/nexus/v1/predictions?date=20261205",
                  "/nexus/v1/predictions?date=2026-13-01", "/nexus/v1/results?from=2026-12-05",
                  "/nexus/v1/results?from=2026-12-05&to=2026-12-01",
                  "/nexus/v1/results?from=2026-01-01&to=2026-12-31"):
            st, b = call(make_api(), p)
            self.assertEqual(st, 400, p)
            self.assertEqual(set(b["error"]), {"code", "message"})

    def test_internal_error_hides_details(self):
        class Boom:
            def read(self, rel):
                raise RuntimeError(f"secret {TOKEN}")
        st, b = call(nx.Api(Boom(), TOKEN), "/nexus/v1/predictions?date=2026-12-05")
        self.assertEqual(st, 500)
        self.assertNotIn(TOKEN, json.dumps(b))

    def test_size_limit(self):
        big = dict(PRED, races={f"20261205-01-{i:02d}": dict(PRED["races"]["20261205-09-08"], rid=f"r{i}")
                                for i in range(1, 100)})
        big["races"]["20261205-01-01"]["paper"] = dict(big["races"]["20261205-01-01"]["paper"],
                                                       tri=[{"c": "1→2→3" * 250000, "p": 0.01, "y": 100}])
        st, b = call(make_api(files={"pred/20261205.json": big}), "/nexus/v1/predictions?date=2026-12-05")
        self.assertEqual(st, 413)


class VersionTest(unittest.TestCase):
    def test_versions_by_date(self):
        self.assertEqual(versions.version_for("20261122", None), "v1")
        self.assertEqual(versions.version_for("20261205", "2026-11-30 20:40"), "v4+m20261130T2040")
        self.assertEqual(versions.version_for("20261206", None), "v5")

    def test_rules_unchanged_without_version_bump(self):
        """買い方を変えたのに版を上げていないと落ちる"""
        sys.path.insert(0, os.path.join(ROOT, "model"))
        import prod
        with open(os.path.join(ROOT, "config", "bet.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        src = json.dumps({"rules": prod.RULES, "patterns": prod.PATTERNS, "types": cfg.get("types")},
                         sort_keys=True, ensure_ascii=False, default=str)
        h = hashlib.sha256(src.encode()).hexdigest()[:16]
        self.assertEqual(h, versions.RULES_HASH,
                         f"買い方が変わっています。versions.py に版を足して RULES_HASH を {h} にしてください")


class HttpTest(unittest.TestCase):
    """本物の HTTP サーバーとしての確認（JSON・UTF-8・ヘッダー）"""

    @classmethod
    def setUpClass(cls):
        api = make_api()
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), nx.make_handler(api))
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path, token=TOKEN, method="GET"):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read()

    def test_http_ok(self):
        st, h, body = self.get("/nexus/v1/predictions?date=2026-12-05")
        self.assertEqual(st, 200)
        self.assertEqual(h["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(len(json.loads(body.decode("utf-8"))), 3)

    def test_http_401(self):
        st, _, body = self.get("/nexus/v1/status", token=None)
        self.assertEqual(st, 401)
        self.assertIn("error", json.loads(body))

    def test_http_post_rejected(self):
        st, _, _ = self.get("/nexus/v1/status", method="POST")
        self.assertEqual(st, 405)


if __name__ == "__main__":
    unittest.main()
