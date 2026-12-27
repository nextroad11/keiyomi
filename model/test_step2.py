"""Step 2 の修正の試験（架空のデータだけ。実データ・秘密は使わない）
使い方：python model/test_step2.py"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent)); sys.path.insert(0, str(Path(__file__).parent.parent / "scraper"))
import train as T, prod, pl, features as F

def ok(c, m):
    print(("合格：" if c else "不合格：") + m)
    if not c: sys.exit(1)

# 1 記録が食い違うレース（払戻の組に着順の無い馬）を見つける
r1 = {"id": "A", "runners": [{"no": 1, "pos": 1}, {"no": 2, "pos": 2}, {"no": 3, "pos": None}, {"no": 4, "pos": 3}], "pay": {"3連単": [{"combo": "1-2-3"}]}}
r2 = {"id": "B", "runners": [{"no": 1, "pos": 1}, {"no": 2, "pos": 2}, {"no": 3, "pos": 3}, {"no": 4, "pos": None}], "pay": {"3連単": [{"combo": "1-2-3"}], "単勝": [{"combo": "1"}]}}
ok(T.conflict_rids([r1, r2]) == {"A"}, "払戻の組に着順の無い馬が入ったレースだけを外す")

# 2 競走中止・失格の馬は残し、取消・除外は外す（runners_frame に pos_text が入る）
race = {"id": "C", "date": "20240101", "jcd": "06", "runners": [
    {"no": i, "pos": (i if i <= 3 else None), "pos_text": {4: "中止", 5: "失格", 6: "取消"}.get(i)} for i in range(1, 7)],
    "odds_final": {str(i): {"win": 2.0 + i} for i in range(1, 6)}}
df = F.runners_frame([race])
ok("pos_text" in df.columns, "runners_frame に pos_text（中止・取消などの文字）が入る")
df["surface"] = "芝"
kept = df[(df.surface != "障害") & df.odds.notna() & ~df.pos_text.isin(T.SCRATCH)]
ok(sorted(kept.no) == [1, 2, 3, 4, 5], "中止・失格の馬（4・5番）は学習に残り、取消（6番）は外れる")

# 3 Plackett-Luce の分母に中止の馬が入る（1着の確率の分母が変わる）
kept = kept.assign(z=np.arange(len(kept), dtype=float))
P_all = pl.pack(kept, ["z"]); P_fin = pl.pack(kept[kept.pos.notna()], ["z"])
ok(P_all["M"].sum() == 5 and P_fin["M"].sum() == 3, "中止・失格の馬を含めると、各着の分母が5頭になる（以前は3頭）")

# 4 半年ごとの区切りと、各区切りより前だけで学習すること
ds = ["20221231", "20230305", "20230625", "20230702", "20231230", "20240106"]
B = T.half_blocks(ds)
ok([b[0] for b in B] == ["20230305", "20230702", "20240106"], "OOS_FROM（2023-03-01）以降を半年ごとに区切る")
ok(all(all(d >= b0 for d in v) for b0, v in B), "各区切りの日付は、その区切りの始め以降だけ（学習はその前だけを使う）")

# 5 L2 正則化：強くすると引き寄せる先（市場だけ）に近づく
rng = np.random.default_rng(0)
dd = []
for _ in range(50):
    Xm = rng.normal(size=(20, 3)).astype(np.float32); okm = np.ones(20, bool); dd.append((Xm, okm, int(rng.integers(20))))
w_strong = np.array(T.fit_bw(dd, l2=1e6)); w_weak = np.array(T.fit_bw(dd, l2=0.0))
ok(np.abs(w_strong - T.BW_W0).max() < 1e-3 and np.abs(w_weak - T.BW_W0).max() > 1e-2, "L2 を強くすると重みが [1,0,0]（市場だけ）に寄る")

# 6 ケリー基準の金額が100円に届かない組は見送り（0円）
st = prod.stakes([{"p": 0.0101, "o": 100.0}, {"p": 0.2, "o": 10.0}], room=50000)
f = (0.0101 * 100 - 1) / 99 * prod.KELLY * prod.BANK
ok(f < 50 and st[0] == 0 and st[1] >= 100, f"ケリーの金額 {f:.0f}円の組は0円（見送り）、十分な組は100円以上")
print("結果：全項目合格")
