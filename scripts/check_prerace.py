"""発走前データの保存の確認（手動）。ログは公開なので、件数と判定だけを出す（オッズ・予想の中身は出さない）。
使い方：APP_PASS=… python scripts/check_prerace.py YYYYMMDD [実行ログを集めたファイル] [元データのフォルダ]
終了コード：0＝照合できて問題なし、1＝食い違いあり、2＝判定できない（外の控えが無い・元データが無いなど、照合そのものができなかった）。
「判定できない」を「問題なし」とは言わない。"""
import os, sys, pathlib, collections
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model")); sys.path.insert(0, str(ROOT / "scraper"))
import prerace, snapshot  # noqa: E402
from store import Store  # noqa: E402


def main(argv, root=ROOT, out=print) -> int:
    date = argv[1]; logf = argv[2] if len(argv) > 2 else None; rawd = argv[3] if len(argv) > 3 else None
    D = Store(root / "data"); O = Store(root / "odds") if (root / "odds").is_dir() else None
    R = Store(pathlib.Path(rawd)) if rawd and (pathlib.Path(rawd) / "enc" / "raw" / date).is_dir() else None
    text = pathlib.Path(logf).read_text(encoding="utf-8", errors="replace") if logf and pathlib.Path(logf).exists() else ""
    anch = prerace.parse_anchors(text, date)
    live = D.read(f"live/{date}.json", None); ent = prerace.read_ledger(D, date, []); fl = prerace.read_fetchlog(D, date, [])
    exl = O.read(f"live/{date}.json", {"races": {}}) if O else {"races": {}}
    if not live:
        out(f"{date}: 予定のデータがありません"); return 2
    cant = []   # 判定できない理由
    ev, notes = fl["events"], fl["notes"]; pages = [e for e in (ent or []) if e["type"] == "page"]
    out(f"{date}: 予定 {len(live['races'])}レース、台帳 {len(ent or [])}行、アクセス {len(ev)}回（成功 {sum(e['ok'] for e in ev)}、失敗 {sum(not e['ok'] for e in ev)}、やり直し {sum(e['try'] > 1 for e in ev)}）")
    if ent:
        out(f"台帳の先頭ハッシュ: {ent[-1].get('h')}（通知で届いた値と見比べる）")
    out("ページの種類ごとの件数: " + str(dict(collections.Counter(prerace.KINDS.get(e.get("kind"), e.get("kind")) for e in pages))))
    out(f"元データの大きさ（暗号化前の合計）: {sum(e.get('bytes', 0) for e in pages)} バイト、ファイルあり {sum(1 for e in pages if e.get('file'))} 件")
    tfm = [30, 20, 15, 10, 5, 3, 1]; exm = [30, 20, 15, 10, 5, 3, 1]
    cov = prerace.coverage(live, exl, tfm, exm)
    out(f"取れた時点（レース数）単複: {cov['tf']}"); out(f"取れた時点（レース数）3連系・2連系: {cov['ex']}")
    hd = collections.Counter(); st = collections.Counter()
    for r in live["races"].values():
        for v in (r.get("tf") or {}).values():
            if v:
                hd["時点の数"] += 1
                for k in ("post", "weather", "going"): hd[k] += k in (v.get("hdr") or {})
                for txt in (v.get("status") or {}).values(): st["取消・除外" if ("取消" in txt or "除外" in txt) else "そのほかの文字"] += 1
    out(f"その時点のページから読めた項目（時点の数）: {dict(hd)}  単勝の欄が数字でなかった数: {dict(st)}")
    out("取れなかった時点・失敗の記録: " + str(dict(collections.Counter(n["type"] + ":" + str(n.get("what")) for n in notes))))
    out("失敗の内訳: " + str(dict(collections.Counter(str(e["status"]) + "/" + str(e["err"]) for e in ev if not e["ok"]))))
    if not ent:
        cant.append("台帳が無い・0行（保存を入れる前の開催日か、全部の削除。外の控えがあれば下に食い違いとして出る）")
    elif ent[0].get("type") != "schedule":
        cant.append("台帳の最初の行が予定レースの一覧でない")
    runs = os.environ.get("RUNS")
    if runs is not None and int(runs or 0) == 0:
        cant.append("その開催日の取得の実行が1つも見つからない：控えを集められない")
    if not anch["anchors"]:
        cant.append("外の控え（ANCHOR の行）が1つも集まっていない：末尾の削除・全部の削除・計算し直しは判定できない")
    if ent and anch["anchors"] and max(n for n, _ in anch["anchors"]) != len(ent):
        cant.append(f"最後の控えは {max(n for n, _ in anch['anchors'])} 行目まで、台帳は {len(ent)} 行：控えより後ろの行は判定できない（最後の保存の控えが集まっていない）")
    unread_runs = int(os.environ.get("UNREAD_RUNS", "0") or 0)
    if unread_runs:
        cant.append(f"実行ログを読めなかった実行が {unread_runs} 回ある：その分の控えが欠けている")
    if not anch["schedules"]:
        cant.append("予定の控え（ANCHOR-SCHEDULE の行）が無い：予定の差し替えは判定できない")
    if any(e.get("file") for e in pages) and R is None:
        cant.append("元データのフォルダが無い：元データの書き換え・削除は判定できない")
    bad = prerace.verify(D, R, date, anch, check_raw=R is not None)
    out(f"外の控え: 台帳 {len(anch['anchors'])}個、予定 {len(anch['schedules'])}個、予測時点の記録 {len(anch['snap'])}個  元データの照合: {'実施' if R else '未実施'}")
    frozen = [rid for rid, p in D.read(f"pred/{date}.json", {"races": {}})["races"].items() if "paper" in p]
    bad2 = snapshot.verify(D, date, expect_rids=frozen) + prerace.verify_snap_anchors(D, date, anch["snap"])
    ch = D.read(f"snap/{date}/chain.json", None)
    if ch and ch.get("entries") and not anch["snap"]:
        cant.append("予測時点の記録の控え（ANCHOR-SNAP の行）が無い：末尾の削除・計算し直しは判定できない")
    out(f"予測時点の記録：固定 {len(frozen)}レース、記録 {len((ch or {}).get('entries', []))}件")
    allbad = bad + bad2
    for m in allbad[:30]: out("  食い違い: " + m)
    for m in cant: out("  判定できない: " + m)
    if allbad:
        out(f"結果: 食い違い {len(allbad)}件"); return 1
    if cant:
        out(f"結果: 判定できない（{len(cant)}件の照合ができなかった）。問題なしとは言えない"); return 2
    out("結果: 照合できた範囲で問題なし"); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
