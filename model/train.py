"""本番用の学習（GitHub Actions で週1回と手動）。全期間のデータで学習して enc/model.json（暗号化）に保存する。

検証（どの作り方・買い方が良いか）はこのファイルではしない。それは model/experiments/ と REPORT.md。
ここでは、検証で決めた作り方を、使えるデータ全部でもう一度学習するだけ。

使い方（GitHub Actions 内）: APP_PASS=... python model/train.py --data data --odds odds
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "scraper"))
import exotic as X  # noqa: E402
import features as F  # noqa: E402
import pl  # noqa: E402
import prod  # noqa: E402
import stage  # noqa: E402
from store import Store  # noqa: E402

START = "20220301"  # これより前は過去走の履歴づくりにだけ使う
OOS_FROM = "20230301"  # 組み合わせの重み BW は、ここから先の各半年を、それより前だけで学習した W3・ST で予測して学習する（時系列の外の予測）
BW_L2, BW_W0 = 10.0, np.array([1.0, 0.0, 0.0])  # BW の L2 正則化：強さと引き寄せる先（市場のオッズだけ）。Step 2 の案（強さは未検証）
SCRATCH = ("取消", "除外")  # 出走していない馬。競走中止・失格の馬は出走しているので学習に残す（research/truth.py と同じ考え方）


def conflict_rids(races) -> set:
    """払戻の組（3連単・3連複・単勝）に、記録では着順の無い馬が入っているレース：記録どうしが食い違うので学習に使わない（research/truth.py の判定不能）"""
    out = set()
    for r in races:
        fin = {str(x["no"]) for x in r["runners"] if x.get("pos") is not None}
        for k in ("3連単", "3連複", "単勝"):
            for p in (r.get("pay") or {}).get(k, []) or []:
                if any(c not in fin for c in str(p.get("combo", "")).split("-") if c):
                    out.add(r["id"])
    return out


def half_blocks(dates):
    """OOS_FROM 以降の開催日を半年ごと（1〜6月・7〜12月）に分ける：[(始めの日, その半年の日付の一覧)]"""
    bl = {}
    for d in dates:
        if d >= OOS_FROM:
            bl.setdefault(d[:4] + ("H1" if d[4:6] <= "06" else "H2"), []).append(d)
    return [(v[0], v) for _, v in sorted(bl.items())]


def fit_win(tr):
    W3 = pl.fit(pl.pack(tr, ["logp_mkt"] + prod.Z), l2=3, stages=3)
    WM = pl.fit(pl.pack(tr, ["logp_mkt"]), l2=3, stages=3)
    ST = stage.fit(pl.pack(tr, ["logp_mkt"] + prod.Z)); ST["wm"] = stage.fit_market(pl.pack(tr, ["logp_mkt"]))
    return W3, WM, ST


def exotic_rows(rows, gidx, byid, W3, WM, ST):
    """3連単・3連複の各レースについて、(種類, [市場, AI, 人気だけ] の対数確率, 有効, 正解の位置) を作る"""
    data = []
    for rid, v in rows:
        g = gidx.get(rid); race = byid.get(rid)
        if g is None or race is None or "3連単" not in race["pay"] or len(race["pay"]["3連単"]) > 1 or len(race["pay"].get("3連複", [])) > 1:
            continue
        nos = v["nos"]; n = len(nos)
        tri = np.frombuffer(base64.b64decode(v["tri"]), dtype="<u4") / 10
        trio = np.frombuffer(base64.b64decode(v["trio"]), dtype="<u4") / 10
        if len(tri) != n * (n - 1) * (n - 2):
            continue
        pos = {no: i for i, no in enumerate(nos)}
        if any(no not in pos for no in g["no"]):
            continue
        sa, sm = prod.strengths(g, W3, WM)
        s_ai, s_mk = np.zeros(n), np.zeros(n)
        for i, no in enumerate(g["no"]):
            s_ai[pos[no]], s_mk[pos[no]] = sa[i], sm[i]
        pt, pmt = X.pl_tri(s_ai), X.pl_tri(s_mk)
        if len(g) == n:
            gs = g.set_index("no").loc[nos]
            st_t, st_m = stage.tri_probs(gs[["logp_mkt"] + prod.Z].to_numpy(float), gs["logp_mkt"].to_numpy(float), ST)
        else:
            st_t = None
        P, C, _ = X.perms(n)
        w3 = [pos[int(x)] for x in race["pay"]["3連単"][0]["combo"].split("-")]
        wt = int(np.where((P[:, 0] == w3[0]) & (P[:, 1] == w3[1]) & (P[:, 2] == w3[2]))[0][0]); sw = sorted(w3)
        wf = int(np.where((C[:, 0] == sw[0]) & (C[:, 1] == sw[1]) & (C[:, 2] == sw[2]))[0][0])
        for k, o, p, m, wi in (("t", tri, pt, pmt, wt), ("f", trio, X.trio_from_tri(pt, n), X.trio_from_tri(pmt, n), wf)):
            q, ok = X.market_prob(o)
            data.append((k, np.stack([np.log(q + 1e-9), np.log(p + 1e-12), np.log(m + 1e-12)], 1).astype(np.float32), ok, wi))
        if st_t is not None:
            q, ok = X.market_prob(tri)
            data.append(("t2", np.stack([np.log(q + 1e-9), np.log(st_t + 1e-12), np.log(st_m + 1e-12)], 1).astype(np.float32), ok, wt))
    return data


def fit_bw(dd, l2=BW_L2, w0=BW_W0):
    """組み合わせの重み：多項ロジット（正解の組の確率の対数尤度）＋ L2 正則化（w0 へ引き寄せる）"""
    def nll(w):
        L = 0; G = np.zeros(3)
        for Xm, ok, wi in dd:
            s = np.where(ok, Xm @ w, -1e9); mx = s.max(); e = np.exp(s - mx) * ok; Zs = e.sum(); p = e / Zs
            if not ok[wi]:
                continue
            L += s[wi] - mx - np.log(Zs); G += Xm[wi] - (p[:, None] * Xm).sum(0)
        d = w - w0
        return -L + l2 * (d @ d), -G + 2 * l2 * d
    return minimize(nll, np.array([0.85, 0.7, -0.5]), jac=True, method="L-BFGS-B").x.tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--odds", default="odds")
    a = ap.parse_args()
    D, O = Store(Path(a.data)), Store(Path(a.odds))
    dates = sorted(p.stem for p in (Path(a.data) / "enc" / "results").glob("*.json"))
    races = prod.load_results(D, dates)
    last = dates[-1]
    print(f"結果 {len(races)}レース（{dates[0]}〜{last}）", flush=True)
    df = F.runners_frame(races)
    df = F.add_figures(df, last)
    df = F.add_history(df)
    df = F.finalize(df)
    # 競走中止・失格の馬も出走していたので、市場の確率・特徴・Plackett-Luce の分母に残す（以前は pos のある馬だけに絞っていた）。
    # 取消・除外（出走していない）と、記録どうしが食い違うレースは外す
    bad = conflict_rids(races)
    df = df[(df.surface != "障害") & df.odds.notna() & ~df.pos_text.isin(SCRATCH) & ~df.rid.isin(bad)].copy().reset_index(drop=True)
    print(f"記録が食い違うので外したレース {len(bad)}、競走中止・失格で残した馬 {int(df.pos.isna().sum())}", flush=True)
    inv = 1 / df.odds; df["p_mkt"] = inv / inv.groupby(df.rid).transform("sum"); df["logp_mkt"] = np.log(df.p_mkt)
    tr = df[df.date >= START]
    W3, WM, ST = fit_win(tr)
    print("勝ち馬モデル 学習", tr.rid.nunique(), "レース", flush=True)
    print("着順ごとの重み 人気だけの段", np.round(ST["wm"], 3), flush=True)

    # 3連複・3連単の組み合わせの重み BW：各半年を、それより前のデータだけで学習した W3・WM・ST で予測し（時系列の外の予測）、
    # その予測だけで BW を学習する（以前は W3・ST と同じ期間の中の予測で学習していた＝学習した期間の中の答えを見ていた）
    byid = {r["id"]: r for r in races}
    gidx = {rid: g for rid, g in df[df.date >= START].groupby("rid", sort=False)}
    data = []
    for b0, bdates in half_blocks([d for d in dates if d >= START]):
        prior = df[(df.date >= START) & (df.date < b0)]
        Wb, WMb, STb = fit_win(prior)
        rows = []
        for d in bdates:
            rows += list(O.read(f"exotic/{d}.json", {"races": {}})["races"].items())
        part = exotic_rows(rows, gidx, byid, Wb, WMb, STb)
        print(f"組み合わせ 時系列の外の予測 {b0}〜 学習 {prior.rid.nunique()} レース → {sum(1 for x in part if x[0] == 'f')} レース", flush=True)
        data += part
    BW = {}
    for k in ("t", "f", "t2"):
        dd = [(Xm, ok, wi) for kk, Xm, ok, wi in data if kk == k]
        BW[k] = fit_bw(dd)
        print("組み合わせ", k, np.round(BW[k], 3), len(dd), "レース", flush=True)
    model = {"version": dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).strftime("%Y-%m-%d %H:%M"),
             "fig_end": last, "train": [START, last], "races_win": int(tr.rid.nunique()), "races_exotic": sum(1 for x in data if x[0] == "f"), "ST": ST,
             "W3": np.asarray(W3).tolist(), "WM": np.asarray(WM).tolist(), "BW": BW, "bw_fit": {"oos_from": OOS_FROM, "l2": BW_L2, "w0": BW_W0.tolist()}, "features": F.FEATURES, "rules": prod.RULES}
    D.write("model.json", model)
    print("model.json を保存しました", model["version"])


if __name__ == "__main__":
    main()
