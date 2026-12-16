import sys, pickle, json, base64, numpy as np, pandas as pd, collections as C, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0,"/home/claude/rs/model"); sys.path.insert(0,"/home/claude/rs/research")
import pl, exotic as X, prod, features as F
import walkforward as WF
FOLD=sys.argv[1]; fn={"F7":"feat2_20250531_20261113","F4":"feat2_20220531_20230531","F2":"feat2_20200531_20210531"}[FOLD]
spec={f[0]:f for f in WF.FOLDS}
M=json.load(open("/tmp/research/wf_meta.json")); B=pd.read_pickle("/tmp/audit2/B.pkl")
races,EX=WF.load(); byid={r["id"]:r for r in races}
df=pd.read_pickle(f"/tmp/research/{fn}.pkl")
_,a0,a1,b0,b1=spec[FOLD]
tr=df[(df.date>=a0)&(df.date<=a1)]; WM=pl.fit(pl.pack(tr,["logp_mkt"]),l2=3,stages=3); print("WM",WM, "train races", tr.rid.nunique())
# z-scores recomputed WITHOUT scratched horses (production style)
df2=df.copy()
for c in F.FEATURES:
    g=df2.groupby("rid")[c]; mu,sd=g.transform("mean"),g.transform("std"); df2["z_"+c]=((df2[c]-mu)/sd.replace(0,np.nan)).fillna(0).clip(-4,4)
dz=np.abs(df2[prod.Z].to_numpy(float)-df[prod.Z].to_numpy(float)).max(1); chg=pd.Series(dz>1e-9).groupby(df.rid.values).any()
print("races whose z-scores change when scratched horses are excluded from the standardisation:", int(chg.sum()), "of", len(chg), " max |dz|", dz.max())
def score(dfx, folds):
    G={rid:g for rid,g in dfx.groupby("rid",sort=False)}; out=[]; chk=C.Counter()
    for f in folds:
        _,_,_,b0,b1=spec[f]; W3=np.array(M[f]["W3"]); bw=M[f]["bw"]; te=dfx[(dfx.date>=b0)&(dfx.date<=b1)]
        for rid in te.rid.unique():
            a=WF.arrays(G.get(rid),byid[rid],EX.get(rid),W3,WM)
            if not a: continue
            pr,_=prod.exotic_probs(a["s_ai"],a["s_mk"],a["tri"],a["trio"],{"f":bw,"t":bw}); pf,okf=pr["f"]
            if pf is None: continue
            scr=len(a["nos"])-len(G[rid]); chk[("scr" if scr else "noscr","n")]+=1
            chk[("scr" if scr else "noscr","sum!=1")]+= abs(pf.sum()-1)>1e-9
            if scr:
                have=set(int(x) for x in G[rid].no); miss=[i for i,no in enumerate(a["nos"]) if no not in have]
                chk[("scr","p>0 on scratched combo")]+= int((pf[np.isin(a["C"],miss).any(1)]>0).any())
                chk[("scr","s_ai sum-1 >1e-7")]+= abs(a["s_ai"].sum()-1)>1e-7
            o=a["trio"]; ev=pf*o; c3=okf&(ev>=1)&(pf>=0.01)&(o>=10)
            for i in np.where(c3)[0]:
                out.append((f,rid,"-".join(str(a["nos"][j]) for j in a["C"][i]),a["pays_f"].get(int(i),0),float(ev[i])))
    return pd.DataFrame(out,columns=["fold","rid","combo","ret","ev"]),chk
folds=["F7","F8"] if FOLD=="F7" else [FOLD]
mine,chk=score(df,folds); print("checks:",dict(chk))
ref=B[B.fold.isin(folds)]; s1=set(zip(mine.rid,mine.combo)); s0=set(zip(ref.rid,ref.combo))
print(f"reproduction {folds}: file bets {len(s0)}, mine {len(s1)}, common {len(s0&s1)}, only file {len(s0-s1)}, only mine {len(s1-s0)}  (W3 rounded 4dp, WM refit)")
print("  ROI file", ref.ret2.sum()/len(ref)/100, "mine", mine.ret.sum()/len(mine)/100)
alt,_=score(df2,folds); s2=set(zip(alt.rid,alt.combo))
print(f"z without scratched: bets {len(s2)}, common with mine {len(s1&s2)}, dropped {len(s1-s2)}, added {len(s2-s1)}, ROI {alt.ret.sum()/len(alt)/100:.4f} vs {mine.ret.sum()/len(mine)/100:.4f}; hits {int((alt.ret>0).sum())} vs {int((mine.ret>0).sum())}")
sr=set(chg.index[chg.values]); m_in=mine[mine.rid.isin(sr)]; a_in=alt[alt.rid.isin(sr)]
print(f"  within affected races: bets {len(m_in)} ROI {m_in.ret.sum()/max(1,len(m_in))/100:.3f} -> bets {len(a_in)} ROI {a_in.ret.sum()/max(1,len(a_in))/100:.3f}")
