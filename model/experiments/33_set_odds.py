"""艇読みAIの考え方の検証（記録だけ、本番は変えない）。
・レースを「1番人気が勝つ／負ける」のAIと世間（単勝オッズ）の見込みの差で分ける
・買い目は「確率の高い順に N 点」を1セットとして、セットの当たる確率 P と合成オッズ M=1/Σ(1/オッズ) を比べ、M≧X かつ P×M>1 のときだけ買う
・券種：3連複・3連単・馬単・馬連。N・X・分け方の幅は基準決め期間（2025-06〜2026-05）だけで決め、採点期間（2026-06〜11/13）に1回だけ当てる
注意：ここの過去データの判断はすべて確定オッズ。11/21以降の本番（締切5分前のオッズ）は別に並べる（34_set_odds_live.py）。"""
import sys, pickle, collections, numpy as np
sys.path.insert(0, "/home/claude/keiyomi/model")
import exotic as X
src = open("/home/claude/keiyomi/model/experiments/18_all_types_rules.py").read()
exec(src.split("rng = np.random")[0].replace('TE = [d for d in data if d["date"] >= "20260601"]', 'TE = [d for d in data if "20260601" <= d["date"] <= "20261113"]'))
for d in VA + TE:
    for t, x in d["types"].items():
        p = probs(x, W[t], t); x["p"] = p; x["ev"] = p * x["o"]
        ks = x["keys"].tolist() if hasattr(x["keys"], "tolist") else x["keys"]
        x["ret"] = np.array([x["pay"].get(k, 0) for k in ks], dtype=np.float64)
TY = ["3連複", "3連単", "馬単", "馬連"]


def prep(d):
    w = d["types"].get("単勝")
    if not w or any(t not in d["types"] for t in TY): return False
    hid = [k[0] for k in w["keys"]]
    # 3連単の組番号の元になった頭数 n を、馬単の当たり組と3連単の当たり組が合う値で決める
    lo = max(max(hid), max(max(k) for k in d["types"]["馬連"]["keys"])) + 1
    tpay = list(d["types"]["3連単"]["pay"].keys()); upay = list(d["types"]["馬単"]["pay"].keys())
    n = None
    for nn in range(lo, lo + 4):
        P_, C_, _ = X.perms(nn)
        if max(d["types"]["3連単"]["keys"]) >= len(P_) or max(d["types"]["3連複"]["keys"]) >= len(C_): continue
        if tpay and upay and tuple(P_[tpay[0]][:2]) != tuple(upay[0]): continue
        n = nn; break
    if n is None: return False
    o_w = np.zeros(n); p_w = np.zeros(n)
    for k, oo, pp in zip(hid, w["o"], w["p"]): o_w[k], p_w[k] = oo, pp
    fav = int(np.argmin(np.where(o_w > 0, o_w, 1e9)))
    q = np.where(o_w > 0, 1 / np.where(o_w > 0, o_w, 1), 0); q = q / q.sum()
    a = p_w / p_w.sum()
    d["n"], d["fav"], d["a_fav"], d["q_fav"] = n, fav, float(a[fav]), float(q[fav])
    o = a.copy(); o[d["fav"]] = 0; s = np.sort(o)[::-1] / max(o.sum(), 1e-12)
    d["share"], d["gap"] = float(s[0]), float(s[0] - s[1])
    P, C, _ = X.perms(n)
    for t in TY:
        x = d["types"][t]; k = x["keys"]
        if t == "3連単": first = P[np.asarray(k)][:, 0]; has = (P[np.asarray(k)] == fav).any(1)
        elif t == "3連複": first = None; has = (C[np.asarray(k)] == fav).any(1)
        elif t == "馬単": first = np.array([kk[0] for kk in k]); has = np.array([fav in kk for kk in k])
        else: first = None; has = np.array([fav in kk for kk in k])
        # 「1番人気が負ける」側の組：順番のある券種は1着が1番人気でない組、順番のない券種は1番人気を含まない組
        x["lose"] = (first != fav) if first is not None else ~has
        x["win"] = (first == fav) if first is not None else has
    d["fav_won"] = d["types"]["単勝"]["pay"].get((fav,), 0) > 0
    d["ok"] = True
    return True


VA = [d for d in VA if prep(d)]; TE = [d for d in TE if prep(d)]
print("基準決め", len(VA), "レース / 採点", len(TE), "レース", flush=True)


def setbet(x, mask, N, Xmin):
    c = np.where(mask & (x["o"] > 0))[0]
    if not len(c): return None
    c = c[np.argsort(-x["p"][c])][:N]
    P = x["p"][c].sum(); M = 1 / (1 / x["o"][c]).sum()
    if M < Xmin or P * M <= 1: return None
    return c


def run(R, side, t, N, Xmin, dmin, extra=None):
    """side: 'lose'＝AIが1番人気の1着率を世間より dmin 以上低く見たレース、'win'＝dmin 以上高く見たレース"""
    rets = []; races = 0; days = collections.Counter(); alld = set()
    for d in R:
        alld.add(d["date"]); diff = d["a_fav"] - d["q_fav"]
        if side == "lose" and diff > -dmin: continue
        if side == "win" and diff < dmin: continue
        if extra and not extra(d): continue
        x = d["types"][t]; c = setbet(x, x[side], N, Xmin)
        if c is None: continue
        races += 1; days[d["date"]] += 1
        r = np.zeros(len(c)); r[:] = x["ret"][c]; rets.append(r)
    if not rets: return None
    flat = np.concatenate(rets); cost = len(flat) * 100
    per = np.array([r.sum() for r in rets]); s = np.sort(per)[::-1]
    return dict(races=races, pts=len(flat), hit=int((per > 0).sum()), roi=flat.sum() / cost,
                ex3=(flat.sum() - s[:3].sum()) / cost, perday=races / len(alld), skip=1 - races / len(R))


f = lambda r: "なし" if not r else f"{r['races']}R {r['pts']}点 的中{r['hit']} 回収率{r['roi']:.1%} 上位3つ除く{r['ex3']:.1%} 1日{r['perday']:.1f}R 見送り{r['skip']:.0%}"

# 1. 分け方：AIと世間の差でレースを分けたときの、今の本番の3連複の成績と1番人気の勝率
print("== 1. AIと世間の1番人気の1着率の差で分けたとき")
cur = dict(th=1.0, pmin=0.01, omin=10)
for nm, R in (("基準決め", VA), ("採点", TE)):
    for lo, hi in ((-1, -0.05), (-0.05, -0.02), (-0.02, 0.02), (0.02, 0.05), (0.05, 1)):
        S = [d for d in R if lo <= d["a_fav"] - d["q_fav"] < hi]
        if not S: continue
        won = np.mean([d["fav_won"] for d in S]); ai = np.mean([d["a_fav"] for d in S]); qq = np.mean([d["q_fav"] for d in S])
        r = run_cur = None
        rets = []
        for d in S:
            x = d["types"]["3連複"]; c = np.where((x["ev"] >= 1) & (x["p"] >= 0.01) & (x["o"] >= 10))[0]; rets += list(x["ret"][c])
        roi = np.sum(rets) / (len(rets) * 100) if rets else float("nan")
        print(f" {nm} 差 {lo:+.2f}〜{hi:+.2f}: {len(S)}R 1番人気の実際の勝率{won:.1%}（AI {ai:.1%}・世間 {qq:.1%}） 今の3連複 {len(rets)}点 回収率{roi:.1%}", flush=True)

# 2・3. セット買い。基準決めで N・X・幅を選ぶ（的中20回以上・1日0.5レース以上）
best = {}
for side in ("lose", "win"):
    for t in TY:
        Ns = (1, 2, 3, 5, 8) if t in ("3連複", "3連単") else (1, 2, 3, 5)
        Ns = Ns + ((12,) if t == "3連単" else ())
        grid = []
        for dmin in (0.0, 0.03, 0.06):
            for N in Ns:
                for Xm in (2, 3, 5, 6, 8, 12, 20):
                    r = run(VA, side, t, N, Xm, dmin)
                    if r and r["hit"] >= 20 and r["perday"] >= 0.5: grid.append(((dmin, N, Xm), r))
        grid.sort(key=lambda g: -g[1]["ex3"])
        if grid:
            best[(side, t)] = grid[0][0]
            print(f"== {'2' if side=='lose' else '3'}. 1番人気が{'負ける' if side=='lose' else '勝つ'}側 {t}：基準決めの上位", flush=True)
            for a, r in grid[:3]: print("  幅", a[0], "点数", a[1], "合成", a[2], "倍以上:", f(r), flush=True)
pickle.dump(best, open("/tmp/set_best.pkl", "wb"))

# 4. 今の本番と並べる
print("== 4. 比べる（基準決めで選んだ設定、採点は1回だけ）")
def cur_run(R):
    rets = []; races = 0; alld = set(); per = []
    for d in R:
        alld.add(d["date"]); x = d["types"]["3連複"]; c = np.where((x["ev"] >= 1) & (x["p"] >= 0.01) & (x["o"] >= 10))[0]
        if len(c): races += 1; rets += list(x["ret"][c]); per.append(x["ret"][c].sum())
    s = np.sort(per)[::-1]; cost = len(rets) * 100
    return dict(races=races, pts=len(rets), hit=int((np.array(per) > 0).sum()), roi=sum(rets) / cost, ex3=(sum(rets) - s[:3].sum()) / cost, perday=races / len(alld), skip=1 - races / len(R))
print(" 今の本番（3連複 期待値≧1・確率≧1%・オッズ≧10）基準決め", f(cur_run(VA)), "| 採点", f(cur_run(TE)), flush=True)
for (side, t), (dmin, N, Xm) in best.items():
    print(f" {'人気が負ける' if side=='lose' else '人気が勝つ'}側 {t} 幅{dmin} {N}点 合成{Xm}倍以上 基準決め", f(run(VA, side, t, N, Xm, dmin)), "| 採点", f(run(TE, side, t, N, Xm, dmin)), flush=True)

# 5. share・gap と当たり（人気が負ける側、基準決めで選んだ3連単・3連複の設定で）
print("== 5. share・gap と当たり（基準決め＋採点、買ったレースだけ）")
for t in ("3連複", "3連単"):
    if ("lose", t) not in best: continue
    dmin, N, Xm = best[("lose", t)]
    for nm, cond in (("share≧0.6・gap≧0.2", lambda d: d["share"] >= 0.6 and d["gap"] >= 0.2), ("share≧0.4", lambda d: d["share"] >= 0.4), ("share<0.4", lambda d: d["share"] < 0.4)):
        print(f"  {t} {nm}:", "基準決め", f(run(VA, "lose", t, N, Xm, dmin, cond)), "| 採点", f(run(TE, "lose", t, N, Xm, dmin, cond)), flush=True)
