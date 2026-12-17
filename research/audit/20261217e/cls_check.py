# 監査役：cls・cls_chg を元の作業用データから自前で計算し、開発者の特徴量（キャッシュ）と比べる。格が「その馬の前走」にも効いているか。
import pickle, json, sys, collections, numpy as np, pandas as pd
R = pickle.load(open("/tmp/ten/races.pkl", "rb")); R = [r for r in R if r["date"] <= "20261113"]
GR = {k: v["grade"] for k, v in json.load(open("/tmp/ten/grades.json"))["grades"].items()}
LV = {"G1": 6, "G2": 5, "G3": 5, "G-": 5, "L": 4, "OP": 4}
def lvl(r, use=True):
    g = GR.get(r["id"]) if use else None
    if g: return LV[g]
    c = r.get("cls") or ""
    for k, v in (("新馬", 0), ("未勝利", 0), ("1勝", 1), ("500万", 1), ("2勝", 2), ("1000万", 2), ("3勝", 3), ("1600万", 3), ("オープン", 4)):
        if k in c: return v
    return np.nan
def table(use):
    hist = collections.defaultdict(list); out = {}
    for r in sorted(R, key=lambda r: r["date"]):
        L = lvl(r, use)
        for x in r["runners"]:
            h = [p for p in hist[x.get("hid")] if p[0] < r["date"]] if x.get("hid") else []
            out[(r["id"], x["no"])] = (L, L - h[-1][1] if h else np.nan, h[-1][2] if h else None)
    # 履歴は日付順に足す（同じ日のレースは p[0] < date で除かれる）
        for x in r["runners"]:
            if x.get("pos") is None and x.get("pos_text") in ("取消", "除外"): continue
            if x.get("hid"): hist[x["hid"]].append((r["date"], L, GR.get(r["id"])))
    return out
mine = table(True)
df = pd.read_pickle(sys.argv[1])[["rid", "no", "date", "cls", "cls_chg", "z_cls_chg", "grade"]]
m = np.array([mine[(a, b)][:2] for a, b in zip(df.rid, df.no)], float); prevg = [mine[(a, b)][2] for a, b in zip(df.rid, df.no)]
eq = lambda a, b: (a == b) | (np.isnan(a) & np.isnan(b))
print("行", len(df), "cls の不一致", int((~eq(df.cls.to_numpy(float), m[:, 0])).sum()), "cls_chg の不一致", int((~eq(df.cls_chg.to_numpy(float), m[:, 1])).sum()))
bad = df[~eq(df.cls_chg.to_numpy(float), m[:, 1])]; print(bad.head(10).to_string()); 
df["prevg"] = prevg; print("前走の格ごとの行数", df.prevg.value_counts(dropna=False).to_dict())
print("前走が G1 の行の cls_chg の分布", df[df.prevg == "G1"].cls_chg.value_counts().sort_index().to_dict())
print("今回が G1 の行の cls_chg の分布", df[df.grade == "G1"].cls_chg.value_counts().sort_index().to_dict())
if len(sys.argv) > 2:
    d0 = pd.read_pickle(sys.argv[2])[["rid", "no", "cls", "cls_chg", "z_cls_chg"]].set_index(["rid", "no"]).loc[list(zip(df.rid, df.no))]
    ch = ~eq(df.cls_chg.to_numpy(float), d0.cls_chg.to_numpy(float)); chz = np.abs(df.z_cls_chg.to_numpy(float) - d0.z_cls_chg.to_numpy(float)) > 1e-12
    print("格なしの特徴量と比べて cls_chg が変わる行", int(ch.sum()), "z_cls_chg が変わる行", int(chz.sum()), "レース", df[chz].rid.nunique(), "/", df.rid.nunique())
    x = df[ch]; print("  変わった行のうち、今回のレースが格つき", int(x.grade.notna().sum()), "前走が格つき", int(x.prevg.notna().sum()))
    # 今回のレースだけが格つき（前走は格なし）の行で z が変わるか＝レース内で定数なので変わらないはず
    only_now = df.grade.isin(["G1", "G2", "G3", "G-"]).to_numpy() & ~pd.Series(prevg).isin(["G1", "G2", "G3", "G-"]).to_numpy()
    print("  今回だけ重賞（前走は重賞でない）の行", int(only_now.sum()), "うち z_cls_chg が変わる", int((only_now & chz).sum()))
# 安田記念 2024（不明→4）の影響：そのレースを前走に持つ行
yid = [r["id"] for r in R if r["date"] == "20240602" and r.get("name") == "安田記念"]; print("安田記念2024", yid, "格", GR.get(yid[0]), "cls(特徴量)", df[df.rid == yid[0]].cls.unique())
