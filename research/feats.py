"""検証用の特徴量。
2026-12-17〜：基準タイムは「時点ごと」（四半期の初日より前のデータだけ）で作る（外部監査 指摘3）。どのレースの特徴量にも、
そのレースより後の情報は入らない。そのため特徴量は学習期間の区切り（train_end）に依らず、全期間を1回作って使い回す。
キャッシュの名前には、コード（model/features.py・この feats.py）と元の作業用データのハッシュを入れる（外部監査 指摘10）。
コードかデータが変わると名前が変わり、古いキャッシュは使われない。"""
import sys, hashlib, time, pathlib
import numpy as np, pandas as pd
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "model"))
import features as F  # noqa: E402

CACHE = pathlib.Path("/tmp/research"); CACHE.mkdir(exist_ok=True)
DATA = pathlib.Path("/tmp/ten/races.pkl")
USE_GRADES = __import__("os").environ.get("KEIYOMI_NO_GRADES") != "1"   # 切り分け用：1 なら格を使わない（以前と同じ、オープンは全部4）
GRADE_FILE = pathlib.Path("/tmp/ten/grades.json")   # レースの格（research/grades.py が JRA 公式の一覧から作る）。無ければ格なしで作る
ASOF = True     # 設定：基準タイムを時点ごとに作る
CUT = "20261113"  # 設定：検証に使うデータの最終日（それより後は速報の不完全な結果が混ざっていたため使わない）
_mem = {}


def build(races, train_end: str, upto: str | None = None) -> pd.DataFrame:
    """upto（含む）までの全出走の特徴量。train_end は ASOF=False のときだけ使う（従来の作り方の再現用）。"""
    rs = [r for r in races if upto is None or r["date"] <= upto]
    import json as _json
    F.GRADES = _json.loads(GRADE_FILE.read_text())["grades"] if USE_GRADES and GRADE_FILE.exists() else {}
    F.GRADES = {k: v["grade"] for k, v in F.GRADES.items() if v.get("grade")}
    df = F.runners_frame(rs)
    df = F.add_figures(df, train_end, asof=ASOF)
    df = F.add_history(df)
    # 出走しない馬（取消・除外＝確定単勝オッズが無い）を外してから、レース内の標準化を行う（本番の prod.zscore_race と同じ順番）。
    # 着順の無い馬（競走中止・失格）は残す。単勝オッズが 0 以下の行も外す（0 で割らない。外部監査 指摘8）。
    df = df[(df.surface != "障害") & df.odds.notna() & (df.odds > 0)].copy().reset_index(drop=True)
    df = F.finalize(df)
    return df


def cache_key() -> str:
    h = hashlib.sha256()
    for f in (ROOT / "model" / "features.py", pathlib.Path(__file__)):
        h.update(f.read_bytes())
    h.update((str(ASOF) + CUT).encode())
    if USE_GRADES and GRADE_FILE.exists(): h.update(GRADE_FILE.read_bytes())   # 格の表が変われば鍵も変わる
    d = hashlib.sha256()
    with open(DATA, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 22), b""):
            d.update(b)
    return h.hexdigest()[:10] + "_" + d.hexdigest()[:10]


def cached(races, train_end, upto):
    """ASOF=True：全期間を1回作って、upto までを切り出す（後のデータは前の特徴量に影響しない。テスト2・3で確認）。"""
    if not ASOF:
        p = CACHE / f"feat_fixed_{cache_key()}_{train_end}_{upto}.pkl"
        if p.exists(): return pd.read_pickle(p)
        df = build(races, train_end, upto); df.to_pickle(p); return df
    key = cache_key()
    if key not in _mem:
        p = CACHE / f"feat_asof_{key}.pkl"
        if p.exists():
            _mem[key] = pd.read_pickle(p)
        else:
            import pickle
            allr = [r for r in pickle.load(open(DATA, "rb")) if r["date"] <= CUT]   # 渡された一覧ではなく、作業用データそのものから作る（呼ぶ側で中身が変わらないように）
            t = time.time(); df = build(allr, "", None); df.to_pickle(p); _mem[key] = df
            print(f"特徴量（時点ごとの基準）: {len(df)}行 {time.time()-t:.0f}秒 キャッシュ {p.name}", flush=True)
    df = _mem[key]
    return df[df.date <= upto].reset_index(drop=True)
