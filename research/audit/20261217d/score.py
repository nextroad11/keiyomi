"""監査役の独立採点：保存された買い目と、元データ（自分で開けた raw_races.pkl / raw_exo.pkl）の払戻から計算し直す。開発者のコードは import しない。"""
import sys, pickle, base64, struct, itertools, collections, numpy as np, pandas as pd
D = sys.argv[1] if len(sys.argv) > 1 else "/tmp/research"
R = pickle.load(open("/tmp/audit4/raw_races.pkl", "rb")); E = pickle.load(open("/tmp/audit4/raw_exo.pkl", "rb"))
FOLDS = {"F1": ("20190601", "20200531"), "F2": ("20200601", "20210531"), "F3": ("20210601", "20220531"), "F4": ("20220601", "20230531"),
         "F5": ("20230601", "20240531"), "F6": ("20240601", "20250531"), "F7": ("20250601", "20260531"), "F8": ("20260601", "20261113")}
def dec(s): b = base64.b64decode(s); return [x / 10 for x in struct.unpack("<%dI" % (len(b) // 4), b)]
_od = {}
def odds(rid, kind):
    if (rid, kind) not in _od:
        v = E[rid]; nos = v["nos"]
        it = itertools.combinations(nos, 3) if kind == "trio" else itertools.permutations(nos, 3)
        _od[(rid, kind)] = dict(zip(("-".join(map(str, c)) for c in it), dec(v[kind])))
    return _od[(rid, kind)]
def pay(rid, kind):
    out = {}
    for p in (R[rid].get("pay") or {}).get(kind, []):
        c = [int(x) for x in p["combo"].replace(" ", "").split("-")]
        if kind == "3連複": c = sorted(c)
        out["-".join(map(str, c))] = p["yen"]
    return out
def scr(rid): return {x["no"] for x in R[rid]["runners"] if x.get("pos") is None and x.get("pos_text") in ("取消", "除外")}
def boot(b, n=4000, seed=7):
    d = b.groupby("date").agg(c=("myret", "size"), r=("myret", "sum")); rng = np.random.default_rng(seed); c, r = d.c.values * 100, d.r.values
    idx = rng.integers(0, len(d), (n, len(d))); return np.percentile(r[idx].sum(1) / c[idx].sum(1), [2.5, 97.5])
def check(b, kind, okind, label):
    b = b.copy(); c = collections.Counter(); my = []
    for x in b.itertuples():
        nums = [int(t) for t in x.combo.split("-")]
        key = "-".join(map(str, sorted(nums) if kind == "3連複" else nums))
        if kind == "3連複" and nums != sorted(nums): c["3連複の組が昇順でない"] += 1
        p = pay(x.rid, kind); y = p.get(key, 0); my.append(y)
        if y != x.ret: c["払戻の不一致"] += 1
        o = odds(x.rid, okind).get(x.combo)
        if o is None or abs(o - x.odds) > 1e-9: c["オッズの不一致"] += 1
        if y and abs(y - x.odds * 100) > 0.5 * 10 + 1e-6: c["的中の払戻≠確定オッズ×100（±5円超）"] += 1
        if set(nums) & scr(x.rid): c["取消・除外の馬を含む"] += 1
        if len(set(nums)) != 3: c["同じ馬が重複"] += 1
        if not set(nums) <= {r["no"] for r in R[x.rid]["runners"]}: c["出走表に無い馬番"] += 1
        a, z = FOLDS[x.fold]
        if not (a <= x.date <= z) or R[x.rid]["date"] != x.date: c["期間・日付の不一致"] += 1
        if R[x.rid].get("surface") == "障害": c["障害"] += 1
    b["myret"] = my
    c["重複した買い目"] = int(b.duplicated(["rid", "combo"]).sum())
    lo, hi = boot(b); fr = b.groupby("fold").apply(lambda x: pd.Series(dict(点=len(x), 的中=int((x.myret > 0).sum()), 回収率=round(x.myret.sum() / len(x) / 100, 4))))
    print(f"\n== {label}: {len(b)}点 レース{b.rid.nunique()} 開催日{b.date.nunique()} 的中{int((b.myret>0).sum())} 払戻計{int(b.myret.sum())} 回収率{b.myret.sum()/len(b)/100:.4f} 95%幅(自分のブートストラップ)[{lo:.3f},{hi:.3f}] 100%超え{int((fr.回収率>1).sum())}/{len(fr)}")
    print(fr.T.to_string()); print("  不整合:", dict(c) or "なし")
    s = np.sort(b.myret.values)[::-1]; print("  最高払戻上位5", s[:5].tolist(), "上位3つを除いた回収率", round((s.sum() - s[:3].sum()) / len(b) / 100, 4), "上位10を除く", round((s.sum() - s[:10].sum()) / len(b) / 100, 4))
    return b
B = pd.read_pickle(D + "/wf_bets.pkl"); W = pd.read_pickle(D + "/wf_races.pkl"); T = pd.read_pickle(D + "/tri_points_bets.pkl")
print("3連複ルールの条件違反", int(((B.ev < 1) | (B.p < 0.01) | (B.odds < 10) | (abs(B.ev - B.p * B.odds) > 1e-9)).sum()))
b = check(B, "3連複", "trio", "3連複 期待値1.0以上"); check(B[B.ev >= 1.1], "3連複", "trio", "3連複 期待値1.1以上"); check(B[B.fold <= "F6"], "3連複", "trio", "3連複 1.0以上 F1-F6")
check(B[(B.ev >= 1.1) & (B.fold <= "F6")], "3連複", "trio", "3連複 1.1以上 F1-F6（開発者の表に無い）"); check(B[(B.ev >= 1.1) & (B.fold <= "F7")], "3連複", "trio", "3連複 1.1以上 F1-F7（開発者の表に無い）")
Tp = T[T.v.str.startswith("本番")]
print("\n3連単 本番ルールの条件違反", int(((Tp.p * Tp.odds < 1) | (Tp.p < 0.01)).sum()), "1レース5点超", int((Tp.groupby("rid").size() > 5).sum()))
check(Tp, "3連単", "tri", "3連単 本番ルール"); check(Tp[Tp.fold <= "F6"], "3連単", "tri", "3連単 本番 F1-F6")
for v in T.v.unique():
    t = T[T.v == v]; bad = 0; hit = 0; tot = 0
    for rid, g in t.groupby("rid"):
        p = pay(rid, "3連単"); y = g.combo.map(lambda c: p.get(c, 0)); bad += int((y.values != g.ret.values).sum()); hit += int((y > 0).sum()); tot += int(y.sum())
    print(f"  3連単 [{v}] {len(t)}点 的中{hit} 回収率{tot/len(t)/100:.4f} 払戻の不一致{bad}")
# 対象レースの網羅：元データの平地レースと wf_races の突き合わせ
print("\n== 対象レースの網羅（元データから数える）")
Wk = W.set_index("rid"); rows = []
for f, (a, z) in FOLDS.items():
    rs = [r for r in R.values() if a <= r["date"] <= z]; flat = [r for r in rs if not (r.get("surface") == "障害" or "障害" in (r.get("name") or "") or "ジャンプ" in (r.get("name") or "") or "障害" in (r.get("course_detail") or ""))]
    inW = [r for r in flat if r["id"] in Wk.index]; miss = [r for r in flat if r["id"] not in Wk.index]
    st = Wk.loc[[r["id"] for r in inW], "status"].value_counts().to_dict()
    rows.append(dict(fold=f, 全レース=len(rs), 平地=len(flat), wfにある=len(inW), wfに無い=len(miss), 無い理由_単勝オッズなし=sum(1 for r in miss if not r.get("odds_final")), 無い理由_その他=sum(1 for r in miss if r.get("odds_final")), **st,
                     不足_3連系オッズなし=sum(1 for r in inW if Wk.loc[r["id"], "status"] == "データ不足" and r["id"] not in E), 不足_払戻なし=sum(1 for r in inW if Wk.loc[r["id"], "status"] == "データ不足" and not (r.get("pay") or {}).get("3連複"))))
print(pd.DataFrame(rows).fillna(0).to_string(index=False)); print("wf_races にあって元データの平地に無い", sum(1 for rid in Wk.index if rid not in R), "wf_races 総数", len(W), "重複", int(W.rid.duplicated().sum()))
miss = W[W.status == "データ不足"]; print("データ不足の月別", miss.date.str[:6].value_counts().sort_index().to_dict())
# 20261113 より後・以前の落ち
print("検証の最終日より後の元データ", sorted({r["date"] for r in R.values() if r["date"] > "20261113"}))
