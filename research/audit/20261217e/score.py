# 監査役の採点：保存された買い目（引数のフォルダ）と、元データ（封）から自分で取り出した払戻だけで、点数・的中・回収率を計算する。開発者のコードは使わない。
import sys, pickle, pandas as pd, numpy as np, hashlib, collections
d = sys.argv[1]; RAW = pickle.load(open("/tmp/audit9/raw_pay.pkl", "rb"))
for f in ("wf_bets.pkl", "wf_races.pkl", "tri_points_bets.pkl"): print(f, hashlib.sha256(open(f"{d}/{f}", "rb").read()).hexdigest())
B = pd.read_pickle(f"{d}/wf_bets.pkl"); T = pd.read_pickle(f"{d}/tri_points_bets.pkl"); W = pd.read_pickle(f"{d}/wf_races.pkl")
def rescored(b, kind):
    ret = []; bad_scr = 0; refund = 0
    for rid, combo in zip(b.rid, b.combo):
        r = RAW[rid]; pay = {c.replace(" ", ""): y for c, y in r["pay"].get(kind, [])}
        scr = {no for no, pos, pt in r["run"] if pos is None and pt in ("取消", "除外")}
        hs = [int(x) for x in combo.split("-")]
        key = "-".join(str(x) for x in (sorted(hs) if kind == "3連複" else hs))
        if set(hs) & scr: bad_scr += 1
        if not pay: refund += 1
        ret.append(pay.get(key, 0))
    return np.array(ret), bad_scr, refund
def show(n, b, ret):
    fr = pd.Series(ret, index=b.index).groupby(b.fold).sum() / (b.groupby("fold").size() * 100)
    print(f"{n}: {len(b)}点 的中{int((ret>0).sum())} 回収率{ret.sum()/len(b)/100:.4f} 100%超え{int((fr>1).sum())}/{len(fr)} 期間別{fr.round(3).tolist()} 点数{b.groupby('fold').size().tolist()}")
ret, bs, rf = rescored(B, "3連複"); print("3連複：保存された ret と自分の採点の不一致", int((ret != B.ret.values).sum()), "取消・除外馬を含む", bs, "払戻なしのレースの買い目", rf, "重複", int(B.duplicated(["rid", "combo"]).sum()))
print("ルール違反（ev<1・p<0.01・odds<10）", int(((B.ev < 1) | (B.p < 0.01) | (B.odds < 10)).sum()), " ev=p*odds のずれ最大", float((B.ev - B.p * B.odds).abs().max()))
show("3連複 期待値1.0以上", B, ret); m = (B.ev >= 1.1).values; show("3連複 期待値1.1以上", B[m], ret[m]); m6 = B.fold.isin(["F1","F2","F3","F4","F5","F6"]).values; show("3連複 1.0以上 F1-F6", B[m6], ret[m6])
m7 = (B.fold != "F8").values & m; show("3連複 1.1以上 F8を除く", B[m7], ret[m7]); m66 = m & m6; show("3連複 1.1以上 F1-F6", B[m66], ret[m66])
s = np.sort(ret)[::-1]; print("最高払戻の上位10点を除いた回収率 1.0以上", round((ret.sum() - s[:10].sum()) / len(B) / 100, 4), " 1.1以上", round((ret[m].sum() - np.sort(ret[m])[::-1][:10].sum()) / m.sum() / 100, 4))
# 開催日単位の入れ替え（自分の種・回数）
def boot(b, ret, n=5000, seed=7):
    g = pd.DataFrame({"date": b.date.values, "r": ret}).groupby("date").agg(c=("r", "size"), r=("r", "sum")); rng = np.random.default_rng(seed); c = g.c.values * 100; r = g.r.values
    s = [r[i].sum() / c[i].sum() for i in (rng.integers(0, len(g), len(g)) for _ in range(n))]; return np.percentile(s, [2.5, 97.5]).round(3).tolist()
print("95%の幅（自分の入れ替え）1.0以上", boot(B, ret), "1.1以上", boot(B[m], ret[m]), "F1-F6", boot(B[m6], ret[m6]))
Tp = T[T.v.str.startswith("本番")]; rt, bs, rf = rescored(Tp, "3連単"); print("3連単 本番：不一致", int((rt != Tp.ret.values).sum()), "取消・除外", bs, "払戻なし", rf, "重複", int(Tp.duplicated(["rid", "combo"]).sum()), "1レース5点超", int((Tp.groupby("rid").size() > 5).sum()))
show("3連単 本番ルール", Tp, rt); m6 = Tp.fold.isin(["F1","F2","F3","F4","F5","F6"]).values; show("3連単 本番 F1-F6", Tp[m6], rt[m6]); print("95%の幅 3連単", boot(Tp, rt), "F1-F6", boot(Tp[m6], rt[m6]))
ra, bs, rf = rescored(T, "3連単"); print("3連単 全9通り", len(T), "不一致", int((ra != T.ret.values).sum()), "的中", int((ra > 0).sum()))
print("検証対象レース", len(W), W.status.value_counts().to_dict(), "同着", int(W.deadheat.fillna(False).sum()))
print("期間別レース数", W.groupby("fold").size().tolist(), "買いレース", W[W.status == "買い"].groupby("fold").size().tolist())
# 同着のレースでの買い目：確定オッズと払戻
dh = set(W[W.deadheat == True].rid); x = B[B.rid.isin(dh)]; print("同着レースの3連複の買い目", len(x), "的中", int((x.ret > 0).sum()), "的中の 払戻/(オッズ×100)", (x[x.ret > 0].ret / (x[x.ret > 0].odds * 100)).round(2).tolist())
