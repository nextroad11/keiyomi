"""第7回（開発担当）：控え集め scripts/collect_anchors.py の変異（3f926da2 で追加したコードを壊す）。mutall.py の DEV と同じ形（MUT = {ID: (説明, [(ファイル, 元, 置き換え)])}）。"""
F = "scripts/collect_anchors.py"
MUT = {
 'C1': ('試行ごとに集めない（最後の試行だけ）', [(F, 'for a in range(1, int(r.get("attempt") or 1) + 1):', 'for a in [int(r.get("attempt") or 1)]:')]),
 'C2': ('ジョブの一覧を取れない試行も「動いていない」に数える', [(F, 'if jobs is not None and not ran:', 'if not ran:')]),
 'C3': ('空のログを読めた試行に数える', [(F, 'if rcl == 0 and lg.strip():', 'if rcl == 0:')]),
 'C4': ('読めない試行の時間の終わりにジョブの終わりを使わない', [(F, 'e = j.get("completed_at") or dt.datetime', 'e = dt.datetime')]),
 'C5': ('行の途中の控えも集める', [(F, 'rb"^[^\\t]*\\t[^\\t]*\\t\\S+ (ANCHOR[-A-Z]* .*)$"', 'rb"^.*?(ANCHOR[-A-Z]* .*)$"')]),
 'C6': ('行末の \\r を落とさない', [(F, 'LINE.match(l.rstrip(b"\\r"))', 'LINE.match(l)')]),
 'C7': ('読めない試行の数を出さない（0 にする）', [(F, 'print(f"UNREAD_RUNS={unread}")', 'print("UNREAD_RUNS=0")')]),
 'C8': ('実行の一覧を取れないとき、読めない実行を 0 にする', [(F, 'print("UNREAD_RUNS=1"); print("UNREAD_SPANS="); print("RUNS=0"); return 2', 'print("UNREAD_RUNS=0"); print("UNREAD_SPANS="); print("RUNS=0"); return 0')]),
 'C9': ('開催日の範囲を日本時間の0時からにしない（UTC の0時から）', [(F, 'lo = f"{(d - dt.timedelta(days=1)).isoformat()}T15:00:00Z"', 'lo = f"{d.isoformat()}T00:00:00Z"')]),
 'C10': ('ジョブの一覧を取れず、ログも読めない試行に時間を付けない', [(F, 'for j in (ran or [{}]):', 'for j in ran:')]),
 'C11': ('ログの取得に失敗しても、途中までの出力を控えに使う', [(F, ' if m] if rcl == 0 else []', ' if m]')]),
 'C12': ('待ち行列のジョブも動いたことにする', [(F, 'if j.get("started_at") and j.get("status") != "queued"]', 'if True]')]),
}
