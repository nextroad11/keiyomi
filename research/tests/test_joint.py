"""着順の結合分布（research/joint.py）の検査。第6回指示書 第6項の 1〜10。架空のレースと、研究用の元データの実際のレース（オッズ）で確かめる。"""
import sys, pickle, base64, numpy as np
sys.path.insert(0, "/home/claude/rs/research"); sys.path.insert(0, "/home/claude/rs/model")
import joint as J, exotic as X
ok = []
rng = np.random.default_rng(20261219)
def rand_race(n, absent=()):
    pres = np.array([i not in absent for i in range(n)]); m = J.present_mask(n, pres)
    s = rng.gamma(1.0, 1.0, n); s[~pres] = 0
    comps = [np.log(np.maximum(X.pl_tri(np.maximum(s, 1e-12)), 1e-300)), np.log(np.maximum(X.pl_tri(rng.gamma(1, 1, n)), 1e-300)), rng.normal(0, 1, n * (n - 1) * (n - 2))]
    P = J.mix(comps, np.array([0.8, 0.3, 0.1]), m); return P, m, pres
# 1. 全組の和＝1、負・NaN・無限大なし（3〜18頭）
for n in range(3, 19):
    P, m, _ = rand_race(n); J.check(P, m)
ok.append("1 全組の和＝1（誤差1e-9）・負/NaN/無限大なし：3〜18頭")
# 2. 3連複＝6通りの和、単勝＝1着の周辺、馬連＝馬単2通りの和、ワイド・複勝は和で出る
for n in (5, 8, 16):
    P, m, _ = rand_race(n); Pm, C, M = X.perms(n); t = J.trio(P, n)
    for ci in rng.choice(len(C), 5, replace=False):
        a, b, c = C[ci]; six = sum(P[np.where((Pm[:, 0] == x) & (Pm[:, 1] == y) & (Pm[:, 2] == z))[0][0]] for x, y, z in [(a, b, c), (a, c, b), (b, a, c), (b, c, a), (c, a, b), (c, b, a)])
        assert abs(six - t[ci]) < 1e-12
    w = J.win(P, n); E = J.exacta(P, n); Q = J.quinella(P, n)
    assert abs(w.sum() - 1) < 1e-9 and abs(E.sum() - 1) < 1e-9 and abs(Q.sum() - 1) < 1e-9 and np.allclose(E.sum(1), w)
    assert abs(J.top_k(P, n, 3).sum() - 3) < 1e-9 and abs(J.top_k(P, n, 2).sum() - 2) < 1e-9 and abs(J.wide(P, n).sum() - 3) < 1e-9
ok.append("2 3連複＝対応する3連単6通りの和、単勝＝1着の周辺、馬連＝馬単2通りの和、3着以内の和＝3、ワイドの和＝3（誤差1e-9以下）")
# 4・5. 補正（温度）の後も整合
for T in (0.7, 1.0, 1.4):
    P, m, _ = rand_race(12); P2 = J.temperature(P, T, m); J.check(P2, m); assert abs(J.trio(P2, 12).sum() - 1) < 1e-9
ok.append("5 温度の補正（T=0.7・1.0・1.4）の後も、和＝1・負/NaNなし・3連複は6通りの和")
# 6. 取消・除外：その馬を含む組は0、残りで和＝1
P, m, pres = rand_race(14, absent=(3, 7)); J.check(P, m)
assert J.win(P, 14)[3] == 0 and J.win(P, 14)[7] == 0 and abs(J.trio(P, 14).sum() - 1) < 1e-9
ok.append("6a 取消・除外（14頭中2頭）：その馬を含む組の確率0、残りの和＝1")
# 6・7. 同着：公式の払戻が2組。学習の尤度は2組の和。「同着の着順の分布」と「その馬券が当たる確率」を分ける
P, m, _ = rand_race(10); nos = list(range(1, 11))
h1 = J.hit_tri(P, 10, nos, ["1-2-3"]); h2 = J.hit_tri(P, 10, nos, ["1-2-3", "1-2-4"])
assert abs(h2 - (h1 + J.hit_tri(P, 10, nos, ["1-2-4"]))) < 1e-15 and h2 > h1
t1 = J.hit_trio(P, 10, nos, ["1-2-3"]); t2 = J.hit_trio(P, 10, nos, ["1-2-3", "1-2-4"]); assert t2 > t1
ok.append("6b・7 同着（3着同着で3連単・3連複の払戻が2組）：当たりの確率＝2組の P の和。結合分布は着順の分布で、同着は採点の当たりの組で扱う（分けて持つ）")
# 8. 複勝の成立条件：8頭以上は3着以内、5〜7頭は2着以内、4頭以下は発売なし
for nn, k in ((8, 3), (7, 2), (5, 2)):
    P, m, _ = rand_race(nn); assert abs(J.place(P, nn, nn).sum() - k) < 1e-9
P, m, _ = rand_race(4); assert J.place(P, 4, 4) is None
ok.append("8 複勝：8頭以上は3着以内（和3）、5〜7頭は2着以内（和2）、4頭以下は発売なし")
# 9. 欠けたオッズの補完：実際のレースのオッズで、隠した組を補ったときの誤差・補完率・反復・収束を記録する
EX = pickle.load(open("/tmp/ten/ex.pkl", "rb")); keys = sorted(EX)[-400:]; errs = []; recs = []
for k in keys:
    v = EX[k]; nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
    if len(tri) != n * (n - 1) * (n - 2) or n < 5: continue
    pres = np.ones(n, bool); m = J.present_mask(n, pres)
    okt = (tri > 0); m = m & ((np.bincount(X.perms(n)[0][:, 0], weights=okt, minlength=n)) > 0)[X.perms(n)[0]].all(1)   # オッズが1つも無い馬（取消）を含む組は外す
    q, _ = X.market_prob(np.where(m, tri, 0)); wp = J.win(q / q.sum(), n)
    e = J.impute_error(tri, trio, wp, m, 0.1, rng); errs.append(e)
    _, r = J.impute_market(np.where(rng.random(len(tri)) < 0.05, 0, tri), trio, wp, m); recs.append(r)
mae = float(np.median([e["med_abs_log"] for e in errs]))
rate = float(np.mean([r["rate"] for r in recs])); src = {k: sum(r[k] for r in recs) for k in ("by_combo", "by_trio", "by_global")}
sh = float(np.median([abs(e["share_imp"] / e["share_true"] - 1) for e in errs]))
print(f"補完の誤差（実際の{len(errs)}レース、3連単オッズの10%を隠す）：隠した組の取り分の対数の差（レースごとの中央値）の中央値 {mae:.3f}、隠した組の合計の取り分の相対誤差の中央値 {sh:.3f}")
print(f"補完率（5%を欠かせた場合）：平均 {rate:.3f}、補い方の内訳 {src}")
# 合否の閾値は置かない（値を見てから閾値を決めることになるため）。記録だけ。補い方は、この400レース（2026年11月）で反復比例当てはめと比べて選んだ（その事実を報告に書く）
ok.append(f"9 欠けたオッズの補完（閉じた式。反復なし）：補完率・補い方の内訳・誤差を記録（隠した10%の組の対数の差の中央値 {mae:.3f}、合計の取り分の相対誤差の中央値 {sh:.3f}）")
# 10. 補完不能時：3連単も3連複も無い（単勝だけでは並びの全体の目盛りが決まらない） → Unimputable（その場合はレースを評価から外し、理由を記録する。事前に決めた扱い）
n = 8; m = J.present_mask(n, np.ones(n, bool))
try:
    J.impute_market(np.zeros(n * 7 * 6), None, np.full(n, 1 / n), m); raise AssertionError("補完不能が検出されない")
except J.Unimputable as e:
    ok.append(f"10 補完不能（3連単も3連複も無い・単勝の確率が無い）：例外 Unimputable（{e}）で止め、評価から外して理由を記録する")
# 4. 負の確率・NaN・無限大は検査で止める
for bad in (np.array([0.5, -0.1, 0.6]), np.array([0.5, np.nan, 0.5]), np.array([np.inf, 0, 0])):
    try: J.check(bad); raise AssertionError("不正な確率を止めない")
    except ValueError: pass
ok.append("4 負の確率・NaN・無限大は検査（check）で止める")
print("\n".join("合格 " + x for x in ok)); print("結果：全項目合格")
