"""第8回（開発担当）：取得と予測の分離（scripts/split8.py・pred8.sh・save8.sh・daily.yml の split の部分）の変異。mutall.py の DEV と同じ形。"""
S = "scripts/split8.py"; P = "scripts/pred8.sh"; V = "scripts/save8.sh"; Y = ".github/workflows/daily.yml"
MUT = {
 'S1': ('予想係の持ち物から pred を外す', [(S, 'OWN = ("pred", "virt", "paper", "snap")', 'OWN = ("virt", "paper", "snap")')]),
 'S2': ('作業場所で予想係の持ち物もハードリンクにする', [(S, 'ignore=lambda d, names: [n for n in names if own(os.path.relpath(os.path.join(d, n), snap / "data"))]', 'ignore=None')]),
 'S3': ('予想の後に写しの SHA-256 を比べない', [(S, '    if now_m != before or manifest(snap, full=False) != meta["files"]:', '    if manifest(snap, full=False) != meta["files"]:')]),
 'S4': ('予想の後に軽い一覧も比べない（SHA-256 だけ）', [(S, '    if now_m != before or manifest(snap, full=False) != meta["files"]:', '    if now_m != before:')]),
 'S5': ('持ち物の外の書き込みを調べない', [(S, '    if wrote:\n        log(root, who="予想係", what="持ち物の外に書いた', '    if False:\n        log(root, who="予想係", what="持ち物の外に書いた')]),
 'S6': ('保存係が予想の出力の一覧を確かめない', [(S, '    if manifest(root / "pred" / pid) != meta["files"]:', '    if False:')]),
 'S7': ('保存係が持ち物の外のパスも写す', [(S, '            if not own(rel):   # 持ち物の外は写さない', '            if False:   # 持ち物の外は写さない')]),
 'S8': ('片づけで使用中の写しも消す', [(S, '        if old not in inuse:\n            shutil.rmtree(root / "snap" / old', '        if True:\n            shutil.rmtree(root / "snap" / old')]),
 'S9': ('作業場所を作るとき、公開の後の写しの変化を確かめない', [(S, '    if manifest(snap, full=False) != meta["files"]:\n        log(root, who="予想係", what="写しが公開の後に変わった（使わない）"', '    if False:\n        log(root, who="予想係", what="写しが公開の後に変わった（使わない）"')]),
 'S10': ('写しに *.tmp も入れる', [(S, 'ignore=shutil.ignore_patterns("*.tmp", "*.tmp*")', 'ignore=None')]),
 'P1': ('予想が失敗しても出力を公開する', [(P, '  if [ $rc -eq 0 ]; then python3 scripts/split8.py finish', '  if true; then python3 scripts/split8.py finish')]),
 'P2': ('同じ写しを何度も予想する', [(P, '  if [ -z "$id" ] || [ "$id" = "$last" ]; then', '  if [ -z "$id" ]; then')]),
 'P3': ('1回だけの指定で終わらない', [(P, '  [ "${KEIYOMI8_ONCE:-}" = 1 ] && break   # 最後の保存の前の1回だけ', '  true')]),
 'V1': ('保存係がロックを取らずに commit する', [(V, '  exec 9>"$LK"; flock 9; tl=$(date +%s.%N)', '  tl=$(date +%s.%N)')]),
 'V2': ('保存係が予想の出力を作業木へ写さない', [(V, '  python3 scripts/split8.py collect --root "$R8" --data data || echo', '  true || echo')]),
 'V3': ('STOP で止まらない', [(V, 'while [ ! -f "$R8/STOP" ]; do\n  if [ -f /tmp/keiyomi_save_now ]', 'while true; do\n  if [ -f /tmp/keiyomi_save_now ]')]),
 'Y1': ('取得係が作業木のロックを取らない', [(Y, '  if [ $SPLIT = 1 ]; then exec 9>$LK; flock 9; lw=', '  if [ $SPLIT = 1 ]; then lw=')]),
 'Y2': ('分けて動かすときも直列の予想と保存をする', [(Y, '  if [ $SPLIT = 1 ]; then t3=$(date +%s.%N); n=$((n+1)); t4=$t3', '  if false; then t3=$(date +%s.%N); n=$((n+1)); t4=$t3')]),
 'Y3': ('写しを公開しない', [(Y, '    python3 scripts/split8.py publish --root $R8 --data data --odds odds --slot', '    true python3 scripts/split8.py publish --root $R8 --data data --odds odds --slot')]),
}
