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
    # 2026-12-17 修正：レース内の標準化は、出走しない馬（取消・除外）を外してから行う（本番の prod.zscore_race と同じ順番）
    df = df[(df.surface != "障害") & df.odds.notna()].copy().reset_index(drop=True)
    df = F.finalize(df)
    # 2026-12-16 修正：着順の無い馬（競走中止・失格）も出走表に残す。以前は df.pos.notna() で外しており、
    # 「この馬は3着以内に来ない」という結果の情報が予想に混ざっていた（独立監査で判明）。
    # 確定単勝オッズの無い馬（出走取消・競走除外＝発走前に分かり、馬券は返還）だけを外す。
    df = df[(df.surface != "障害") & df.odds.notna()].copy().reset_index(drop=True)
    inv = 1 / df.odds; df["p_mkt"] = inv / inv.groupby(df.rid).transform("sum"); df["logp_mkt"] = np.log(df.p_mkt)
    return df


def cached(races, train_end, upto):
    p = CACHE / f"feat3_{train_end}_{upto}.pkl"   # feat3 = 中止馬を残す＋取消・除外を履歴と標準化から外す版
    if p.exists():
        return pd.read_pickle(p)
    t = time.time(); df = build(races, train_end, upto); df.to_pickle(p)
    print(f"特徴量 {train_end}/{upto}: {len(df)}行 {time.time()-t:.0f}秒", flush=True)
    return df
