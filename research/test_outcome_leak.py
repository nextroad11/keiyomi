"""結果の混入テスト：採点するレースの結果（着順・タイム・通過順・上がり）を消しても、
そのレースの出走表（頭数）と特徴量が変わらないことを確かめる。変わるなら結果が予想に混ざっている。"""
import sys, pickle, copy, numpy as np
sys.path.insert(0, "/home/claude/rs/model"); sys.path.insert(0, "/home/claude/rs/research")
import feats, prod

races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if "20240101" <= r["date"] <= "20240630"]
last = max(r["date"] for r in races); COLS = prod.Z
base = feats.build(races, "20240531"); b = base[base.date == last].set_index(["rid", "no"])
masked = copy.deepcopy(races)
for r in masked:
    if r["date"] == last:
        for x in r["runners"]:
            for k in ("pos", "pos_text", "time", "margin", "corner", "f3", "pop"):
                x[k] = None
m = feats.build(masked, "20240531"); m = m[m.date == last].set_index(["rid", "no"])
dnf = sum(1 for r in races if r["date"] == last for x in r["runners"] if x.get("pos") is None and x.get("pos_text") == "中止")
assert len(b) == len(m), f"結果を消すと出走表の頭数が変わる（{len(b)} → {len(m)}）＝結果の混入"
assert (b.index.sort_values() == m.index.sort_values()).all()
d = np.nanmax(np.abs(b.loc[m.index, COLS].to_numpy(float) - m[COLS].to_numpy(float)))
assert d < 1e-9, f"結果を消すと特徴量が変わる（最大差 {d}）"
print(f"合格：{last} の {len(b)}頭（うち競走中止 {dnf}頭）で、結果を消しても出走表と特徴量は同じ")
