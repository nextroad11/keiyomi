src=open('/home/claude/keiyomi/model/experiments/33_set_odds.py').read()
exec(src.split("# 1. 分け方")[0])
print("== 条件をゆるめた一覧（基準決め、的中8回以上）")
for side in ("lose","win"):
    for t in TY:
        grid=[]
        for dmin in (0.0,0.02):
            for N in ((1,2,3,5,8) if t in ("3連複","3連単") else (1,2,3,5)):
                for Xm in (1.5,2,3,5,6,8,12,20):
                    r=run(VA,side,t,N,Xm,dmin)
                    if r and r["hit"]>=8: grid.append(((dmin,N,Xm),r))
        grid.sort(key=lambda g:-g[1]["ex3"])
        print(side,t, "候補数",len(grid), *[f"\n   {a}: {f(r)} | 採点 {f(run(TE,side,t,*a[1:],a[0]))}" for a,r in grid[:2]])
# P×M>1 になるレースの割合
import numpy as np
for t in TY:
    c=0
    for d in VA:
        x=d["types"][t]
        for N in (1,3,5):
            cc=np.where(x["o"]>0)[0]; cc=cc[np.argsort(-x["p"][cc])][:N]
            if x["p"][cc].sum()/(1/x["o"][cc]).sum()>1: c+=1; break
    print(t,"確率の高い順に1・3・5点で P×M>1 になるレース", f"{c/len(VA):.1%}")
