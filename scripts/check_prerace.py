"""発走前データの保存の確認（手動）。ログは公開なので、件数と判定だけを出す（オッズ・予想の中身は出さない）。
使い方：APP_PASS=… python scripts/check_prerace.py YYYYMMDD [実行ログを集めたファイル] [元データのフォルダ]
実行ログのファイルには、その開催日の「開催日の取得」の実行ログ（ANCHOR の行を含む）を入れる。無ければ、外の控えとの照合は「未実施」と出す。"""
import sys, pathlib, collections
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import prerace, snapshot, re  # noqa: E402
from store import Store  # noqa: E402

date = sys.argv[1]; logf = sys.argv[2] if len(sys.argv) > 2 else None; rawd = sys.argv[3] if len(sys.argv) > 3 else None
D = Store(ROOT / "data"); O = Store(ROOT / "odds") if (ROOT / "odds").is_dir() else None
R = Store(pathlib.Path(rawd)) if rawd and pathlib.Path(rawd).is_dir() else None
text = pathlib.Path(logf).read_text(encoding="utf-8", errors="replace") if logf and pathlib.Path(logf).exists() else ""
anch = prerace.parse_anchors(text, date) if text else None
live = D.read(f"live/{date}.json", None); led = D.read(f"ledger/{date}.json", None); fl = D.read(f"fetchlog/{date}.json", None)
exl = O.read(f"live/{date}.json", {"races": {}}) if O else {"races": {}}
if not live: print(f"{date}: 予定のデータがありません"); sys.exit(1)
ent = (led or {}).get("entries", []); ev = (fl or {}).get("events", []); notes = (fl or {}).get("notes", [])
print(f"{date}: 予定 {len(live['races'])}レース、台帳 {len(ent)}行、アクセス {len(ev)}回（成功 {sum(e['ok'] for e in ev)}、失敗 {sum(not e['ok'] for e in ev)}、やり直し {sum(e['try'] > 1 for e in ev)}）")
print("ページの種類ごとの件数:", dict(collections.Counter(prerace.KINDS.get(e.get("kind"), e.get("kind")) for e in ent if e["type"] == "page")))
print("元データの大きさ（暗号化前の合計）:", sum(e.get("bytes", 0) for e in ent if e["type"] == "page"), "バイト、ファイルあり", sum(1 for e in ent if e.get("file")), "件")
tfm = [30, 20, 15, 10, 5, 3, 1]; exm = sorted({int(m) for r in exl["races"].values() for m in r if str(m).isdigit()} | {30, 15, 10, 5, 3, 1}, reverse=True)
cov = prerace.coverage(live, exl, tfm, exm)
print("取れた時点（レース数）単複:", cov["tf"]); print("取れた時点（レース数）3連系・2連系:", cov["ex"])
hd = collections.Counter(); st = 0
for r in live["races"].values():
    for v in (r.get("tf") or {}).values():
        if v:
            for k in ("post", "weather", "going"): hd[k] += k in (v.get("hdr") or {})
            hd["時点の数"] += 1; st += bool(v.get("status"))
print("その時点のページから読めた項目（時点の数）:", dict(hd), " 取消・除外の表示があった時点:", st)
print("取れなかった時点・失敗の記録:", dict(collections.Counter(n["type"] + ":" + str(n.get("what")) for n in notes)))
print("失敗の内訳:", dict(collections.Counter(str(e["status"]) + "/" + str(e["err"]) for e in ev if not e["ok"])))
bad = prerace.verify(D, R, date, anch, check_raw=R is not None)
print("外の控え:", "未実施（実行ログなし）" if anch is None else f"控え {len(anch['anchors'])}個、予定の控え {'あり' if anch['schedule'] else 'なし'}", " 元データの照合:", "実施" if R else "未実施（元データのフォルダなし）")
print("台帳の検査:", "問題なし" if not bad else f"食い違い {len(bad)}件")
for m in bad[:20]: print("  ", m)
sn = [(int(n), h) for d, n, h in re.findall(r"ANCHOR-SNAP (\d{8}) n=(\d+) head=([0-9a-f]{64})", text) if d == date]
frozen = [rid for rid, p in D.read(f"pred/{date}.json", {"races": {}})["races"].items() if "paper" in p]
last = max(sn) if sn else None
bad2 = snapshot.verify(D, date, expect_head={"head": last[1], "count": last[0]} if last else None, expect_rids=frozen)
print(f"予測時点の記録：固定 {len(frozen)}レース、控え {len(sn)}個、検査:", "問題なし" if not bad2 else f"食い違い {len(bad2)}件")
for m in bad2[:20]: print("  ", m)
sys.exit(1 if bad or bad2 else 0)
