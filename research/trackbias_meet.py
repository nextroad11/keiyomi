import sys, pickle, numpy as np, pandas as pd
sys.path.insert(0,"/home/claude/keiyomi/research"); sys.path.insert(0,"/home/claude/keiyomi/model")
from walkforward import SEED
import trackbias3 as T3
races=[r for r in pickle.load(open("/tmp/ten/races.pkl","rb")) if r["date"]<="20261113"]
meta=pd.DataFrame([{"rid":r["id"],"kai":r.get("kai"),"day":r.get("day"),"surface":r.get("surface")} for r in races])
X=pd.read_pickle("/tmp/research/tb3_perrace.pkl").merge(meta[["rid","day"]],on="rid",how="left")
def ci(x):
    dd=x.groupby("date").d.agg(["sum","size"]); rng=np.random.default_rng(SEED); s,c=dd["sum"].values,dd["size"].values
    bs=[s[i].sum()/c[i].sum() for i in (rng.integers(0,len(dd),len(dd)) for _ in range(2000))]; return np.percentile(bs,[2.5,97.5]).round(5)
X["dg"]=pd.cut(X.day,[0,2,4,6,12],labels=["1〜2日目","3〜4日目","5〜6日目","7日目〜"])
print("■ トラックバイアスの上乗せ（開催の何日目か別、未学習6年）")
for k,g in X.groupby("dg"): print(k, round(g.d.mean(),5), ci(g), len(g))
print("■ 芝だけ")
for k,g in X[X.surface=="芝"].groupby("dg"): print(k, round(g.d.mean(),5), ci(g), len(g))
# 偏りそのものが開催の進みで変わるか：人気以上に走った分と、序盤の位置・馬番の連動（全期間・レース単位の傾き）
H=T3.horse_table(races).merge(meta[["rid","day"]],on="rid")
H=H[(H.date>="20190601")&(H.date<="20250531")]
def slope(g,col): return (g[col]*g.s).sum()/(g[col]**2).sum()
print("■ 偏りの大きさ（正＝後ろ・外ほど人気以上に走る）")
for surf in ("芝","ダート"):
    for k,g in H[H.surface==surf].groupby(pd.cut(H[H.surface==surf].day,[0,2,4,6,12],labels=["1〜2日目","3〜4日目","5〜6日目","7日目〜"])):
        rids=g.rid.unique(); rng=np.random.default_rng(SEED)
        G={r:x for r,x in g.groupby("rid")}
        bsF=[];bsI=[]
        for _ in range(300):
            s=pd.concat([G[r] for r in rng.choice(rids,len(rids))]); bsF.append(slope(s,"c")); bsI.append(slope(s,"i"))
        print(surf,k,"前後 %.4f [%.4f,%.4f]  内外 %.4f [%.4f,%.4f] n=%d"%(slope(g,"c"),*np.percentile(bsF,[2.5,97.5]),slope(g,"i"),*np.percentile(bsI,[2.5,97.5]),len(rids)))
