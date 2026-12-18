"""自動テスト17項目（研究計画書12章の7項目＋本番との一致＋履歴＋外部監査の指摘の再現＋最適化の収束）。1つでも落ちたら、その検証結果は有効としない。
使い方：python3 research/tests/run_all.py  （先に research/walkforward.py を実行して買い目ファイルを作っておく）"""
import sys, pickle, copy, base64, subprocess, traceback, pathlib, numpy as np, pandas as pd
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import exotic as X, pl, prod, stage, scoring  # noqa: E402

R = pickle.load(open("/tmp/ten/races.pkl", "rb")); BY = {r["id"]: r for r in R}; EX = pickle.load(open("/tmp/ten/ex.pkl", "rb"))
B = pd.read_pickle("/tmp/research/wf_bets.pkl"); W = pd.read_pickle("/tmp/research/wf_races.pkl")
T = pd.read_pickle("/tmp/research/tri_points_bets.pkl")   # 3連単の検証の買い目（tri_points.py、全9通り）
import feats as _feats
DF = _feats.cached(None, "", "20261113"); COLS = ["logp_mkt"] + prod.Z


def sample_races(k=400, seed=1):
    rng = np.random.default_rng(seed); te = DF[DF.date >= "20260601"]; rids = [r for r in te.rid.unique() if r in EX]
    for rid in rng.choice(rids, min(k, len(rids)), replace=False):
        g = te[te.rid == rid]; v = EX[rid]; nos = v["nos"]; n = len(nos)
        if len(g) != n or set(g.no) != set(nos): continue
        tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
        if len(tri) != n * (n - 1) * (n - 2): continue
        yield rid, g.set_index("no").loc[nos], n, tri, trio


def t1_outcome_leak():
    out = subprocess.run([sys.executable, "/home/claude/rs/research/test_outcome_leak.py"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-300:]
    return out.stdout.strip().splitlines()[-1]


def t2_future_leak():
    """後の日付のデータを消しても、それより前のレースの特徴量が変わらない"""
    import feats
    rs = [r for r in R if "20230101" <= r["date"] <= "20240630"]; cut = "20240331"
    a = feats.build(rs, "20231231"); b = feats.build([r for r in rs if r["date"] <= cut], "20231231")
    a = a[a.date <= cut].set_index(["rid", "no"]); b = b.set_index(["rid", "no"])
    assert len(a) == len(b); d = np.nanmax(np.abs(a.loc[b.index, prod.Z].to_numpy(float) - b[prod.Z].to_numpy(float)))
    assert d < 1e-9, d
    return f"{len(b)}頭で、{cut} より後のデータを消しても特徴量は同じ（最大差 {d:.1e}）"


def _probs(g, n, tri, trio, rng):
    K = len(COLS); W3 = np.r_[0.85, rng.normal(0, 0.05, K - 1)]; WM = np.array([0.9])
    ST = {"w": W3.tolist(), "D": rng.normal(0, 0.02, (2, K)).tolist(), "wm": [1.0, 0.8, 0.7]}
    Xg = g[COLS].to_numpy(float); lm = g["logp_mkt"].to_numpy(float)
    # 本番と同じ道筋（prod.strengths は合計1に正規化して返す）。X.pl_tri は入力の合計が1であることが前提（自分では正規化しない）
    s_ai, s_mk = prod.strengths(g.reset_index(), W3, WM); assert abs(s_ai.sum() - 1) < 1e-9 and abs(s_mk.sum() - 1) < 1e-9
    st = stage.tri_probs(Xg, lm, ST); bw = [0.7, 0.8, -0.5]
    pr, pt = prod.exotic_probs(s_ai, s_mk, tri, trio, {"t": bw, "f": bw, "t2": bw}, stage=st)
    return pr, pt, st


def t3_normalization():
    rng = np.random.default_rng(3); m = 0; worst = 0
    for rid, g, n, tri, trio in sample_races():
        pr, pt, st = _probs(g, n, tri, trio, rng)
        for name, v in (("PLの3連単", pt), ("着順ごとの3連単AI", st[0]), ("着順ごとの3連単人気", st[1]), ("PLの3連複", X.trio_from_tri(pt, n)), ("混ぜた3連単", pr["t"][0]), ("混ぜた3連複", pr["f"][0])):
            if v is None: continue
            e = abs(float(v.sum()) - 1); worst = max(worst, e); assert e < 1e-6, (rid, name, v.sum()); assert (v >= 0).all()
        for k in ("t", "f"):
            p, ok = pr[k]
            if p is not None: assert p[~ok].sum() == 0, (rid, "オッズの無い組に確率がある")
        m += 1
    assert m >= 200, m
    return f"{m}レース×6種類の確率で、合計が1（最大のずれ {worst:.1e}）、負の値なし、オッズの無い組は0"


def t4_exclusivity():
    rng = np.random.default_rng(4); m = 0
    for rid, g, n, tri, trio in sample_races(200, 2):
        P, C, M = X.perms(n); assert (P[:, 0] != P[:, 1]).all() and (P[:, 1] != P[:, 2]).all() and (P[:, 0] != P[:, 2]).all()
        assert len(P) == n * (n - 1) * (n - 2) and len(C) == n * (n - 1) * (n - 2) // 6
        pr, pt, st = _probs(g, n, tri, trio, rng)
        for v in (pt, st[0], pr["t"][0]):
            if v is None: continue
            top3 = sum(np.bincount(P[:, k], weights=v, minlength=n) for k in range(3))
            assert abs(top3.sum() - 3) < 1e-6 and (top3 <= 1 + 1e-9).all(), (rid, top3.sum(), top3.max())
            for k in range(3): assert abs(np.bincount(P[:, k], weights=v, minlength=n).sum() - 1) < 1e-6
        f = X.trio_from_tri(pt, n); j = rng.integers(0, len(C)); assert abs(f[j] - pt[M == j].sum()) < 1e-12 and (M == j).sum() == 6
        m += 1
    return f"{m}レースで、同じ馬が2つの着順に入る並びなし、各馬の3着以内の確率は1以下で合計3、3連複は3連単6通りの合計"


def _race(pay, runners):
    return {"pay": pay, "runners": runners}


def t5_deadheat():
    run = [{"no": i, "pos": p, "pos_text": None} for i, p in ((1, 1), (2, 2), (3, 3), (4, 3), (5, 5))]
    r = _race({"3連複": [{"combo": "1-2-3", "yen": 800}, {"combo": "1-2-4", "yen": 1200}]}, run)
    got = scoring.settle([((3, 1, 2), 100), ((1, 2, 4), 200), ((1, 2, 5), 100)], r, "3連複")
    assert got == [(800.0, False), (2400.0, False), (0.0, False)], got
    dh = W[W.deadheat == True]; assert len(dh) > 0 and (dh.status != "データ不足").all()
    b = B[B.rid.isin(dh.rid)]; hits = 0
    for x in b.itertuples():
        want = scoring.pays(BY[x.rid], "3連複").get(x.combo, 0); assert x.ret == want, (x.rid, x.combo, x.ret, want); hits += want > 0
    dt = {rid for rid in T.rid.unique() if len(scoring.pays(BY[rid], "3連単")) > 1}; th = 0
    for x in T[T.rid.isin(dt)].itertuples():
        want = scoring.pays(BY[x.rid], "3連単").get(x.combo, 0); assert x.ret == want, (x.rid, x.combo); th += want > 0
    return f"同着の払戻を組ごとに採点。3連複の検証に同着 {len(dh)}レース（買い目 {len(b)}点、的中 {hits}点が公式と一致）、3連単の検証に同着 {len(dt)}レース（的中 {th}点が公式と一致）"


def t6_refund():
    run = [{"no": 1, "pos": 1, "pos_text": None}, {"no": 2, "pos": 2, "pos_text": None}, {"no": 3, "pos": 3, "pos_text": None},
           {"no": 4, "pos": None, "pos_text": "除外"}, {"no": 5, "pos": None, "pos_text": "中止"}, {"no": 6, "pos": None, "pos_text": "取消"}]
    r = _race({"3連複": [{"combo": "1-2-3", "yen": 500}], "3連単": [{"combo": "2-1-3", "yen": 3000}]}, run)
    assert scoring.settle([((1, 2, 4), 300), ((1, 2, 6), 100), ((1, 2, 5), 100), ((1, 2, 3), 100)], r, "3連複") == [(300, True), (100, True), (0.0, False), (500.0, False)]
    assert scoring.settle([((2, 1, 3), 100), ((1, 2, 3), 100), ((4, 1, 2), 100)], r, "3連単") == [(3000.0, False), (0.0, False), (100, True)]
    assert scoring.settle([((1, 2, 3), 100)], _race({}, run), "3連複") == [(100, True)]   # 不成立：全額返還
    tk = _race({"3連複": [{"combo": "特払", "yen": 70}]}, run)   # 特払い：買った全員に100円につき70円（取消・除外の馬を含む買い目は返還が先）
    assert scoring.settle([((1, 2, 3), 200), ((1, 2, 5), 100), ((1, 2, 4), 100)], tk, "3連複") == [(140.0, False), (70.0, False), (100, True)]
    bad = 0
    for rid, g in B.groupby("rid"):
        sc = scoring.scratched(BY[rid])
        if sc: bad += sum(any(int(h) in sc for h in c.split("-")) for c in g.combo)
    assert bad == 0, bad
    badt = 0
    for rid, g in T.groupby("rid"):
        sc = scoring.scratched(BY[rid])
        if sc: badt += sum(any(int(h) in sc for h in c.split("-")) for c in g.combo)
    assert badt == 0, badt
    return f"3連単の買い目 {len(T)}点にも取消・除外の馬を含むものは0。" + f"取消・除外の馬を含む買い目は返還、競走中止は外れ、不成立は全額返還。検証の買い目 {len(B)}点に取消・除外の馬を含むものは0"


def t7_scoring():
    bad = 0; hit = 0
    for x in B.itertuples():
        want = scoring.pays(BY[x.rid], "3連複").get(x.combo, 0); bad += x.ret != want; hit += want > 0
    assert bad == 0, bad
    top = {rid: set(scoring.pays(BY[rid], "3連複")) for rid in B.rid.unique()}
    order = 0
    for rid, combos in top.items():
        fin = sorted([r for r in BY[rid]["runners"] if r.get("pos")], key=lambda r: r["pos"])[:3]
        if len(combos) == 1 and len(fin) == 3: order += "-".join(str(n) for n in sorted(r["no"] for r in fin)) not in combos
    assert order == 0, order
    badt = 0; hitt = 0
    for x in T.itertuples():
        want = scoring.pays(BY[x.rid], "3連単").get(x.combo, 0); badt += x.ret != want; hitt += want > 0
    assert badt == 0, badt
    return f"3連単の買い目 {len(T)}点も公式の払戻と一致（的中 {hitt}点）。" + f"買い目 {len(B)}点すべてで、払戻が公式の払戻と一致（的中 {hit}点）。公式の当たりの組は着順の上位3頭と一致"


def t8_prod_match():
    """研究の特徴量（レース内の標準化・人気の確率）が、本番の計算（prod.zscore_race）と同じになる"""
    import features as F
    rng = np.random.default_rng(8); rids = rng.choice(DF.rid.unique(), 600, replace=False); worst = 0; sc = 0
    for rid in rids:
        g = DF[DF.rid == rid]; z = prod.zscore_race(g[["odds", "runs", "sex"] + [c for c in F.FEATURES if c not in ("runs_log", "female")]])
        d = np.nanmax(np.abs(z[COLS].to_numpy(float) - g[COLS].to_numpy(float))); worst = max(worst, d); assert d < 1e-9, (rid, d)
        sc += bool(scoring.scratched(BY[rid]))
    assert sc > 0
    return f"600レース（うち取消・除外の馬がいるレース {sc}）で、標準化と人気の確率が本番の計算と一致（最大差 {worst:.1e}）"


def t9_history_scratch():
    """出走取消・競走除外は過去走として数えない"""
    import feats
    rs = [r for r in R if "20240101" <= r["date"] <= "20240630"]; df = feats.build(rs, "20240531"); n = 0
    seen = {}
    for r in sorted(rs, key=lambda r: r["date"]):
        if r.get("surface") == "障害" and False: continue
        for x in r["runners"]:
            if x.get("pos") is None and x.get("pos_text") in ("取消", "除外"): continue
            seen.setdefault(x.get("hid"), []).append(r["date"])
    d = df.set_index(["rid", "no"])
    for r in rs:
        if r["date"] < "20240601": continue
        for x in r["runners"]:
            k = (r["id"], x["no"])
            if k in d.index and x.get("hid"):
                want = min(10, sum(1 for t in seen.get(x["hid"], []) if t < r["date"])); got = int(d.loc[k, "runs"])
                assert got == want, (k, got, want); n += 1
    return f"{n}頭で、出走回数が『取消・除外を除いた、それより前の出走』の数と一致"


def t10_external_audit():
    """外部監査（ChatGPT）の指摘10件の再現テスト。指摘6（設計上の食い違い）以外は「再現しない」になっていること"""
    out = subprocess.run([sys.executable, "/home/claude/rs/research/tests/external_audit_repro.py"], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-300:]
    import json as _j; res = _j.load(open("/tmp/research/external_audit_repro.json")); bad = []
    for k, v in res.items():
        if k == "6": continue
        if not str(v.get("判定", "")).startswith("再現しない"): bad.append((k, v.get("判定")))
    assert not bad, f"まだ再現する指摘：{bad}"
    return "指摘1〜5・7〜10は再現しなくなった。指摘6（3連複と3連単の確率の食い違い）は設計上のもので未修正（数字は external_audit_repro の出力）"


def t11_fits():
    """8期間の最適化がすべて収束し、係数が有限"""
    import json as _j; n = 0; bad = []
    for f in ("wf_fits.json", "tri_fits.json"):
        for x in _j.load(open(f"/tmp/research/{f}")):
            n += 1
            if not (x["success"] and x["finite"] and x["fun_finite"]): bad.append((f, x["name"], x["message"]))
    assert n > 0 and not bad, bad
    return f"最適化 {n}回すべて収束、係数は有限"


def t12_deadheat_order():
    """同着馬の並び順（表の行の順）を入れ替えても、尤度と学習した係数が変わらない（第2回指示書 第5条）。試験用データと実データの両方で確かめる"""
    out = subprocess.run([sys.executable, "/home/claude/rs/research/tests/test_deadheat.py"], capture_output=True, text=True)
    assert out.returncode == 0, (out.stdout[-300:], out.stderr[-300:])
    tr = DF[(DF.date >= "20230101") & (DF.date <= "20241231")]; P = pl.pack(tr, COLS); nt = len(P["T"]); assert nt >= 10, nt
    rng = np.random.default_rng(12); w = np.r_[0.85, rng.normal(0, 0.05, len(COLS) - 1)]; th = np.r_[w, rng.normal(0, 0.02, 2 * len(COLS))]
    tied_rids = {P["rids"][r] for r in P["T"]}
    def shuffle(seed):
        r = np.random.default_rng(seed); key = pd.Series(r.random(len(tr)), index=tr.index)
        # 同着のあるレースは全部の行を、ほかのレースもまとめて、レースの中で行の順を入れ替える（レースの順は変えない）
        return tr.assign(_k=key).sort_values(["date", "rid", "_k"], kind="stable").drop(columns="_k")
    base_order = tr.sort_values(["date", "rid"], kind="stable"); Pb = pl.pack(base_order, COLS)
    l0, g0 = pl._loglik(w, Pb, 3.0, 3); s0 = stage._ll(th, Pb, len(COLS))[0]; n0 = len(pl.FITS); w0 = pl.fit(Pb, l2=3, name="テスト12 基準")
    dl = dg = ds = dw = 0.0
    for seed in (1, 2):
        P2 = pl.pack(shuffle(seed), COLS); assert len(P2["T"]) == nt
        l1, g1 = pl._loglik(w, P2, 3.0, 3); dl = max(dl, abs(l1 - l0)); dg = max(dg, float(np.abs(g1 - g0).max())); ds = max(ds, abs(stage._ll(th, P2, len(COLS))[0] - s0))
        dw = max(dw, float(np.abs(pl.fit(P2, l2=3, name=f"テスト12 入れ替え{seed}") - w0).max()))
    del pl.FITS[n0:]
    assert dl < 1e-6 and dg < 1e-6 and ds < 1e-6 and dw < 1e-5, (dl, dg, ds, dw)
    return f"試験用データ：{out.stdout.strip().splitlines()[-2][3:]}。実データ（2023〜2024年、同着のあるレース {nt}）：行の順を2通り入れ替えて、尤度の差 {dl:.1e}、勾配の差 {dg:.1e}、着順別モデルの尤度の差 {ds:.1e}、学習した係数の差 {dw:.1e}"


def t13_fit_stability():
    """最適化：終了理由・関数値・勾配と、初期値を変えたときの解の一致（第2回指示書 第9条）。加えて、8期間の全最適化で1レースあたりの勾配が十分小さいこと"""
    import json as _j
    out = subprocess.run([sys.executable, "/home/claude/rs/research/tests/test_fit_stability.py"], capture_output=True, text=True)
    assert out.returncode == 0, (out.stdout[-400:], out.stderr[-300:])
    g = []; fits = []
    for f in ("wf_fits.json", "tri_fits.json"): fits += _j.load(open(f"/tmp/research/{f}"))
    for x in fits:
        if x.get("grad_max_per_race") is not None: g.append(x["grad_max_per_race"])
    assert g and max(g) < 1e-5, max(g)
    return out.stdout.strip().splitlines()[-1][3:] + f"。8期間の最適化 {len(fits)}回の、1レースあたりの勾配の最大は {max(g):.1e}"


def t14_grades():
    """レースの格：公式の一覧との1対1の照合、1着馬を鍵にしていないこと（第3回指示書 第6項）"""
    out = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parent / "test_grades.py")], capture_output=True, text=True)
    assert out.returncode == 0, (out.stdout[-300:], out.stderr[-400:])
    return out.stdout.strip().splitlines()[-1][3:]


def t15_known_data_issues():
    """データの既知の食い違い（着順と公式の払戻が違うレース）が増えも減りもしていない（独立監査 第5回の指摘5）"""
    out = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parent / "test_known_data_issues.py")], capture_output=True, text=True)
    assert out.returncode == 0, (out.stdout[-300:], out.stderr[-400:])
    return out.stdout.strip().splitlines()[-1][3:]


def t16_e2e():
    """学習から予測・採点までの一貫テスト（架空のデータ。第5回指示書 第6項）"""
    out = subprocess.run([sys.executable, str(pathlib.Path(__file__).resolve().parent / "test_e2e.py")], capture_output=True, text=True)
    assert out.returncode == 0, (out.stdout[-300:], out.stderr[-400:])
    return " ／ ".join(l[3:60] for l in out.stdout.strip().splitlines() if l.startswith("合格"))


def t17_jump():
    """障害レースの判定：レース名（surface_of）と、出走条件の欄（age に「障害」）が全レースで一致する（研究側の独立監査 #17）"""
    import features as F
    both = sum(1 for r in R if (F.surface_of(r) == "障害") and ("障害" in str(r.get("age", ""))))
    diff = [r["id"] for r in R if (F.surface_of(r) == "障害") != ("障害" in str(r.get("age", "")))]
    assert not diff and both > 1000, (both, diff[:5])
    return f"{len(R)}レース中、障害 {both}レースで2つの判定が一致（食い違い0）"


if __name__ == "__main__":
    ok = True
    for name, fn in (("1 結果の混入", t1_outcome_leak), ("2 未来データの混入", t2_future_leak), ("3 確率の正規化", t3_normalization), ("4 着順の排他性", t4_exclusivity),
                     ("5 同着", t5_deadheat), ("6 取消・返還", t6_refund), ("7 採点", t7_scoring),
                     ("8 本番と研究の一致", t8_prod_match), ("9 取消・除外を過去走に入れない", t9_history_scratch),
                     ("10 外部監査の指摘の再現テスト", t10_external_audit), ("11 最適化の収束", t11_fits), ("12 同着馬の並び順", t12_deadheat_order), ("13 最適化の安定性", t13_fit_stability), ("14 レースの格", t14_grades), ("15 データの既知の食い違い", t15_known_data_issues), ("16 学習から採点までの一貫テスト", t16_e2e), ("17 障害レースの判定", t17_jump)):
        try:
            print(f"合格 {name}：{fn()}", flush=True)
        except Exception as e:  # noqa: BLE001
            ok = False; print(f"不合格 {name}：{type(e).__name__} {str(e)[:300]}", flush=True); traceback.print_exc(limit=2)
    print("結果：全項目合格" if ok else "結果：不合格あり（検証結果は有効としない）"); sys.exit(0 if ok else 1)
