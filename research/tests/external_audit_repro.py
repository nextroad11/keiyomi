"""外部監査（ChatGPT）の指摘10件の再現テスト。修正の前後で同じものを実行し、結果を比べる。
各項目は「再現した（指摘は妥当）／再現しない／一部」を、実際のコードとデータで確かめた事実だけで出す。"""
import os, sys, re, copy, json, pickle, base64, tempfile, pathlib, warnings, collections, subprocess
import numpy as np, pandas as pd
os.environ.setdefault("APP_PASS", "test-only-not-real"); os.environ["KEIYOMI_DEV"] = "0"
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research"); sys.path.insert(0, "/home/claude/rs/scraper")
import features as F, pl, exotic as X, prod, stage, feats, snapshot  # noqa: E402
from scipy.optimize import minimize
R = pickle.load(open("/tmp/ten/races.pkl", "rb")); EX = pickle.load(open("/tmp/ten/ex.pkl", "rb")); BY = {r["id"]: r for r in R}
out = {}


def item(n, title, fn):
    try:
        res = fn()
    except Exception as e:  # noqa: BLE001
        res = {"判定": "テスト自体が失敗", "例外": f"{type(e).__name__}: {str(e)[:200]}"}
    out[n] = res; print(f"[{n}] {title}\n    " + json.dumps(res, ensure_ascii=False, default=str), flush=True)


def r1():
    s = open("/home/claude/rs/research/repro.sh").read()
    lines = [i + 1 for i, l in enumerate(s.splitlines()) if "|| true" in l and not l.strip().startswith("#") and ("python" in l or "tests" in l)]
    ends_fail = "exit 1" in s and "TEST_RC" in s
    return {"判定": "再現した" if (lines or not ends_fail) else "再現しない", "テストの実行結果を無視する行": lines, "テストが落ちたら失敗として終わる": ends_fail}


def r2():
    from store import Store
    def fresh():
        D = Store(pathlib.Path(tempfile.mkdtemp())); d = "20991231"
        for k in range(3):
            snapshot.save(D, snapshot.build(f"r{k}", d, {"card": {"runners": [{"no": 1}]}}, None, None, [], {"horses": [k]}, {}, {}))
        return D, d
    res = {}
    D, d = fresh(); c = D.read(f"snap/{d}/chain.json"); c["entries"] = c["entries"][:-1]; D.write(f"snap/{d}/chain.json", c); (D.data / "enc" / "snap" / d / "r2.json").unlink()
    res["末尾の記録を消す"] = "検知できない" if snapshot.verify(D, d) == [] else "検知した"
    D, d = fresh()
    for f in (D.data / "enc" / "snap" / d).glob("*.json"): f.unlink()
    res["全部消す"] = "検知できない" if snapshot.verify(D, d) == [] else "検知した"
    D, d = fresh(); x = D.read(f"snap/{d}/r1.json"); x["outputs"]["horses"] = ["改変"]; x["hash"]["outputs"] = snapshot.sha(x["outputs"]); D.write(f"snap/{d}/r1.json", x, gz=True)
    import hashlib; c = D.read(f"snap/{d}/chain.json"); prev = ""
    for e in c["entries"]:
        e["sha256"] = snapshot.sha(D.read(f"snap/{d}/{e['rid']}.json")); e["link"] = hashlib.sha256((prev + e["sha256"]).encode()).hexdigest(); prev = e["link"]
    D.write(f"snap/{d}/chain.json", c)
    res["書き換えて連鎖を計算し直す"] = "検知できない" if snapshot.verify(D, d) == [] else "検知した"
    try:
        head = snapshot.head(D, d) if hasattr(snapshot, "head") else None
        if head is not None:
            D, d = fresh(); h0 = snapshot.head(D, d); n0 = 3
            c = D.read(f"snap/{d}/chain.json"); c["entries"] = c["entries"][:-1]; D.write(f"snap/{d}/chain.json", c); (D.data / "enc" / "snap" / d / "r2.json").unlink()
            res["外に控えた先頭ハッシュ・件数と照合（末尾の削除）"] = "検知した" if snapshot.verify(D, d, expect_head=h0) else "検知できない"
            D, d = fresh(); h0 = snapshot.head(D, d)
            for f in (D.data / "enc" / "snap" / d).glob("*.json"): f.unlink()
            res["外に控えた先頭ハッシュ・件数と照合（全部消す）"] = "検知した" if snapshot.verify(D, d, expect_head=h0) else "検知できない"
            D, d = fresh(); h0 = snapshot.head(D, d); x = D.read(f"snap/{d}/r1.json"); x["outputs"]["horses"] = ["改変"]; x["hash"]["outputs"] = snapshot.sha(x["outputs"]); D.write(f"snap/{d}/r1.json", x, gz=True)
            import hashlib as _h; c = D.read(f"snap/{d}/chain.json"); prev = ""
            for e in c["entries"]:
                e["sha256"] = snapshot.sha(D.read(f"snap/{d}/{e['rid']}.json")); e["link"] = _h.sha256((prev + e["sha256"]).encode()).hexdigest(); prev = e["link"]
            D.write(f"snap/{d}/chain.json", c)
            res["外に控えた先頭ハッシュ・件数と照合（書き換えて連鎖を計算し直す）"] = "検知した" if snapshot.verify(D, d, expect_head=h0) else "検知できない"
    except Exception as e:  # noqa: BLE001
        res["外部の控えとの照合"] = f"失敗 {e}"
    anchored = [k for k in res if "外に控えた" in k]
    if anchored:   # 修正後：外の控えと照合すれば3つとも検知できるか
        ok = all(res[k] == "検知した" for k in anchored)
        return dict(res, 判定="再現しない（外の控えと照合すれば検知できる。控えが無ければ原理的に検知できない）" if ok else "再現した")
    bad = [k for k, v in res.items() if v == "検知できない"]
    return dict(res, 判定="再現した" if bad else "再現しない")


def r3():
    rs = [r for r in R if "20230101" <= r["date"] <= "20240630"]; te = "20240531"
    base = feats.build(rs, te); pert = copy.deepcopy(rs)
    for r in pert:
        if "20240401" <= r["date"] <= te:
            for x in r["runners"]:
                if x.get("time"):
                    m = re.match(r"(?:(\d+):)?(\d+)\.(\d)", x["time"])
                    if m: x["time"] = f"{int(m.group(1) or 0)}:{int(m.group(2)) + 2:02d}.{m.group(3)}" if int(m.group(2)) < 57 else x["time"]
    p2 = feats.build(pert, te)
    a = base[base.date < "20240401"].set_index(["rid", "no"]); b = p2[p2.date < "20240401"].set_index(["rid", "no"])
    cols = ["fig_last", "fig_best", "fig_mean", "f3_last", "f3_best"]
    d = np.abs(a[cols].to_numpy(float) - b.loc[a.index, cols].to_numpy(float)); ch = np.nansum(d > 1e-9, axis=0)
    return {"判定": "再現した" if ch.sum() else "再現しない", "内容": "学習期間の後ろ2か月（2024-04〜05）の走破タイムを2秒遅くすると、それより前（〜2024-03）のレースの特徴量が変わるか",
            "変わった行数（項目別）": dict(zip(cols, ch.tolist())), "対象の行数": len(a), "変化の最大": float(np.nanmax(d)), "変化の平均（変わった行）": float(np.nanmean(d[d > 1e-9])) if (d > 1e-9).any() else 0.0}


def r4():
    df = pd.DataFrame({"rid": ["a"] * 5, "pos": [1, 1, 3, 4, np.nan], "x": [0.1, 0.2, 0.3, 0.4, 0.5]}); P = pl.pack(df, ["x"])
    n = collections.Counter()
    for r in R:
        if r["date"] < "20170301" or r.get("surface") == "障害": continue
        ps = [x["pos"] for x in r["runners"] if x.get("pos") in (1, 2, 3)]
        c = collections.Counter(ps)
        if c[1] > 1: n["1着同着"] += 1
        if c[2] > 1: n["2着同着"] += 1
        if c[3] > 1: n["3着同着"] += 1
        if len(ps) and (c[1] != 1 or c[2] > 1 or c[3] > 1 or (c[1] == 1 and c[2] == 0 and c[3] >= 1)): n["上位3頭に同着を含むレース"] += 1
    O = P["O"][0].tolist()
    return {"判定": "再現した" if -1 in O else "再現しない", "内容": "着順 [1,1,3,4,なし] のレースを学習用に詰めた結果（各着の馬の位置。-1はその着を学習に使わない）", "O": O,
            "意味": "同着の2頭目は1着としても2着としても扱われず、2着の段が抜ける。3着の段ではまだ残っている馬として負け側に入る" if -1 in O else "同着の馬が順に各段に入る", "データ上の件数": dict(n)}


def _arr(rid):
    v = EX.get(rid); r = BY[rid]; nos = v["nos"]; n = len(nos)
    tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10; trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
    return nos, n, tri, trio


def r5():
    import scoring
    cnt = collections.Counter(); ex_races = 0
    for rid, v in EX.items():
        r = BY.get(rid)
        if r is None or r["date"] < "20190601": continue
        sc = scoring.scratched(r)
        if not sc: continue
        nos, n, tri, trio = _arr(rid)
        if len(tri) != n * (n - 1) * (n - 2): continue
        ex_races += 1; P, C, _ = X.perms(n); bad = np.array([no in sc for no in nos])
        cnt["3連複：取消・除外の馬を含むのにオッズがある組"] += int(((bad[C].any(1)) & (trio > 0)).sum()); cnt["3連単：同上"] += int(((bad[P].any(1)) & (tri > 0)).sum())
    src = open("/home/claude/rs/research/walkforward.py").read()
    explicit = "mask_f" in src.split("def arrays")[1].split("def fit_bw")[0]
    return {"判定": "一部再現" if not explicit else "再現しない", "取消・除外の馬がいるレース（2019-06〜）": ex_races, **cnt,
            "コード": "walkforward.arrays は取消・除外の馬に強さ 1e-6 を置き、明示のマスクは無い。買われないのはオッズが0だから（データ頼み）" if not explicit else "明示のマスクあり"}


def r6():
    m = json.load(open("/tmp/research/wf_meta.json"))["F7"]; tm = json.load(open("/tmp/research/tri_points_meta.json"))["meta"]["F7"]
    df = feats.cached(R, "20250531", "20260531"); COLS = ["logp_mkt"] + prod.Z
    tr = df[(df.date >= "20220301") & (df.date <= "20250531")]; ST = stage.fit(pl.pack(tr, COLS)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
    W3 = np.array(m["W3"]); te = df[df.date >= "20250601"]; ratios = []; l1 = []
    rng = np.random.default_rng(6)
    for rid in rng.choice(te.rid.unique(), 400, replace=False):
        if rid not in EX: continue
        g = te[te.rid == rid]; nos, n, tri, trio = _arr(rid)
        if len(g) != n or set(g.no) != set(nos) or len(tri) != n * (n - 1) * (n - 2): continue
        gs = g.set_index("no").loc[nos]; sa, sm = prod.strengths(gs.reset_index(), W3, [0.9])
        st = stage.tri_probs(gs[COLS].to_numpy(float), gs["logp_mkt"].to_numpy(float), ST)
        pr, _ = prod.exotic_probs(sa, sm, tri, trio, {"t": m["bw"], "f": m["bw"], "t2": tm["bw_t2"]}, stage=st)
        if pr["f"][0] is None or pr["t"][0] is None: continue
        f_from_t = X.trio_from_tri(pr["t"][0], n); pf = pr["f"][0]; k = pf > 0.005
        ratios += (f_from_t[k] / pf[k]).tolist(); l1.append(float(np.abs(f_from_t - pf).sum()))
    q = np.percentile(ratios, [5, 25, 50, 75, 95]).round(3).tolist()
    return {"判定": "再現した（設計上の食い違い。修正していない）", "内容": "最終の3連複の確率と、最終の3連単の確率を同じ3頭の6通りで合計したものの比（確率0.5%以上の組、F7の採点期間から抜き取り）",
            "レース数": len(l1), "比の分布（5・25・50・75・95%点）": q, "1レースあたりの確率の食い違いの合計（平均）": round(float(np.mean(l1)), 4),
            "意味": "3連複と3連単は別々に実オッズと混ぜて正規化しているので、同じ3頭でも確率が一致しない"}


def r7():
    df = feats.cached(R, "20250531", "20260531"); COLS = ["logp_mkt"] + prod.Z
    tr = df[(df.date >= "20220301") & (df.date <= "20250531")]; P = pl.pack(tr, COLS); res = {}
    r = minimize(pl._loglik, np.zeros(len(COLS)), args=(P, 3, 3), jac=True, method="L-BFGS-B")
    res["勝ち馬モデル（L-BFGS-B）"] = {"収束": bool(r.success), "反復": int(r.nit), "係数が有限": bool(np.isfinite(r.x).all()), "勾配の最大": float(np.abs(r.jac).max())}
    r = minimize(stage._ll, np.zeros(3 * len(COLS)), args=(P, len(COLS)), jac=True, method="L-BFGS-B")
    res["着順ごとの重み（L-BFGS-B）"] = {"収束": bool(r.success), "反復": int(r.nit), "係数が有限": bool(np.isfinite(r.x).all()), "勾配の最大": float(np.abs(r.jac).max())}
    src = {f: open(f"/home/claude/rs/{f}").read() for f in ("model/pl.py", "model/stage.py", "research/walkforward.py", "research/tri_points.py")}
    checked = {f: bool(re.search(r"check_fit\(", s)) for f, s in src.items()}
    nm = "Nelder-Mead" in src["model/stage.py"]
    logs = {}
    for f in ("wf_fits.json", "tri_fits.json"):
        p = pathlib.Path("/tmp/research") / f
        if p.exists():
            L = json.load(open(p)); logs[f] = {"件数": len(L), "収束しなかった": [x["name"] for x in L if not x["success"]], "有限でない": [x["name"] for x in L if not x["finite"]]}
    notconv = any(v["収束しなかった"] or v["有限でない"] for v in logs.values())
    return {"判定": "再現した" if (not all(checked.values()) or notconv or not logs) else "再現しない", "収束・有限性を確かめているファイル": checked, "F7での実測": res, "8期間の実行の記録": logs or "まだ無い（検証を実行すると作られる）",
            "補足": "人気だけの段の重み（stage.fit_market）は Nelder-Mead で、収束の確認も勾配も無い" if nm else ""}


def r8():
    res = {}
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        q, ok = X.market_prob(np.zeros(6)); res["オッズが全部0のときの market_prob"] = "NaN が出る" if np.isnan(q).any() else "NaNなし"
        p = X.pl_tri(np.array([1.0, 0.0, 0.0, 0.0])); res["強さが1頭だけ正のときの pl_tri"] = "NaN/inf" if not np.isfinite(p).all() else f"有限（合計 {p.sum():.3g}）"
        t = stage.tri_from_scores([np.array([0.0, -800.0, -800.0, -800.0])] * 3, 4); res["スコアの差が極端なときの tri_from_scores"] = "NaN/inf が出る" if not np.isfinite(t).all() else f"有限（合計 {t.sum():.3g}）"
        b = X.blend([np.zeros(4)], np.array([1.0]), np.zeros(4, bool)); res["有効な組が0のときの blend"] = "NaN が出る" if np.isnan(b).any() else "NaNなし"
        g = pd.DataFrame({"odds": [2.0, 0.0, 5.0], "runs": [1, 2, 3], "sex": ["牡", "牝", "牡"], **{c: [0.1, np.nan, 0.3] for c in F.FEATURES if c not in ("runs_log", "female")}})
        try:
            z = prod.zscore_race(g); res["単勝オッズ0の馬がいるときの zscore_race"] = "inf/NaN が出る" if not np.isfinite(z[["logp_mkt"] + prod.Z].to_numpy(float)).all() else "有限"
        except ValueError as e:
            z = None; res["単勝オッズ0の馬がいるときの zscore_race"] = f"はっきりエラーで止まる（{str(e)[:20]}…）"
        try:
            g2 = prod.zscore_race(g.assign(odds=[2.0, 3.0, 5.0])); g2.loc[g2.index[1], "logp_mkt"] = np.nan
            sa, sm = prod.strengths(g2, np.r_[0.85, np.zeros(19)], [0.9]); res["logp_mkt が欠けたときの strengths"] = "NaN が出る" if np.isnan(sa).any() else "NaNなし"
        except ValueError as e:
            res["logp_mkt が欠けたときの strengths"] = f"はっきりエラーで止まる（{str(e)[:20]}…）"
        res["警告の数"] = len(w)
    bad = [k for k, v in res.items() if isinstance(v, str) and ("NaN が" in v or "inf/NaN が" in v or "NaN/inf が" in v)]
    return dict(res, 判定="再現した" if bad else "再現しない", 該当=bad)


def r9():
    c = collections.Counter()
    for r in R:
        if r.get("surface") == "障害": continue
        c[(r.get("cls") or "", F.class_level(r.get("cls"), r.get("name")))] += 1
    tab = sorted(((k[0], k[1], v) for k, v in c.items()), key=lambda x: -x[2])
    cases = {s: F.class_level(s, "") for s in ("GI", "GII", "GIII", "G1", "G2", "G3", "GⅠ", "GⅡ", "GⅢ", "ＧⅠ", "ＧⅡ", "ＧⅢ", "JpnI", "J・GⅠ", "リステッド", "L", "オープン", "")}
    want = {"GI": 6, "GII": 5, "GIII": 5, "G1": 6, "G2": 5, "G3": 5, "GⅠ": 6, "GⅡ": 5, "GⅢ": 5, "ＧⅠ": 6, "ＧⅡ": 5, "ＧⅢ": 5}
    wrong = {k: (cases[k], v) for k, v in want.items() if cases[k] != v}
    return {"判定": "再現した" if wrong else "再現しない", "表記ごとの結果が期待と違うもの（結果, 期待）": wrong, "データにあるクラス表記と割り当て（表記, 段階, レース数）": tab[:25], "表記の種類": len(tab)}


def r10():
    src = open("/home/claude/rs/research/feats.py").read()
    keyed = "cache_key()" in src.split("def cached")[1] and "sha256" in src.split("def cache_key")[1].split("def cached")[0]
    if keyed:   # 実際に、コードの中身が変わると鍵が変わることを確かめる
        k0 = feats.cache_key(); f = pathlib.Path(feats.__file__); orig = f.read_bytes()
        try:
            f.write_bytes(orig + b"\n# x\n"); keyed = feats.cache_key() != k0
        finally:
            f.write_bytes(orig)
    return {"判定": "再現した" if not keyed else "再現しない", "内容": "特徴量キャッシュの名前に、コード・データ・設定のハッシュが入っているか", "入っている": keyed}


for n, t, f in ((1, "repro.sh がテスト失敗を無視する", r1), (2, "snapshot の改変検知の抜け道", r2), (3, "add_figures の学習期間内の時間的な混入", r3), (4, "同着馬の学習処理", r4),
                (5, "取消・除外の馬の確率マスク", r5), (6, "3連複と3連単の最終確率の整合性", r6), (7, "最適化の収束確認", r7), (8, "ゼロ除算・NaN・極端値", r8), (9, "class_level のグレード表記", r9), (10, "特徴量キャッシュの無効化", r10)):
    item(n, t, f)
json.dump(out, open("/tmp/research/external_audit_repro.json", "w"), ensure_ascii=False, indent=1, default=str)
