"""期間ごとに作り直す特徴量（基準タイムは各期間の学習データだけで作る）。"""
import sys, pickle, time, pathlib
import numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
import features as F  # noqa: E402

CACHE = pathlib.Path("/tmp/research"); CACHE.mkdir(exist_ok=True)


def build(races, train_end: str, upto: str | None = None) -> pd.DataFrame:
    """train_end までのデータで基準タイムを作り、upto（含む）までの全出走の特徴量を返す。"""
    rs = [r for r in races if upto is None or r["date"] <= upto]
    df = F.runners_frame(rs)
    df = F.add_figures(df, train_end)
    df = F.add_history(df)
    df = F.finalize(df)
    df = df[(df.surface != "障害") & df.pos.notna() & df.odds.notna()].copy().reset_index(drop=True)
    inv = 1 / df.odds; df["p_mkt"] = inv / inv.groupby(df.rid).transform("sum"); df["logp_mkt"] = np.log(df.p_mkt)
    return df


def cached(races, train_end, upto):
    p = CACHE / f"feat_{train_end}_{upto}.pkl"
    if p.exists():
        return pd.read_pickle(p)
    t = time.time(); df = build(races, train_end, upto); df.to_pickle(p)
    print(f"特徴量 {train_end}/{upto}: {len(df)}行 {time.time()-t:.0f}秒", flush=True)
    return df
