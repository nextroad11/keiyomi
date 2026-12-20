"""第7回指示書 第3項 GitHub 実環境試験用の**架空**データ（実在の馬・騎手・調教師・レースは1つも含まない。馬の番号は 99 で始まる架空のもの）。

乱数の種を固定して、架空の馬3,000頭・騎手150人・調教師100人の過去の結果（2021-06〜2025-12、約3,000レース）と、
3連複・3連単の架空のオッズ（exotic）、偽のサイト用の出走表（cards.json）を作る。試験用の合言葉（test-only-not-real）で
本番と同じ形（enc/results・enc/exotic）に暗号化して置く。公開の試験用ブランチに置いてよいのは、この架空データだけ。
使い方: APP_PASS=test-only-not-real python3 trial7/gen_synth.py <出力先> [--seed 7]
"""
import base64
import datetime as dt
import itertools
import json
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from store import Store  # noqa: E402

VEN = {"05": "東京", "06": "中山", "09": "阪神", "08": "京都"}


def main():
    out = Path(sys.argv[1]); seed = int(sys.argv[sys.argv.index("--seed") + 1]) if "--seed" in sys.argv else 7
    rng = random.Random(seed); nrng = np.random.default_rng(seed)
    horses = [{"hid": f"99{i:08d}", "name": f"カクウ{i:04d}", "ab": nrng.normal(0, 1), "sex": rng.choice("牡牝セ")} for i in range(3000)]
    jockeys = [{"jid": f"9{i:05d}", "name": f"騎手{i:03d}", "sk": nrng.normal(0, 0.3)} for i in range(150)]
    trainers = [f"調教師{i:03d}" for i in range(100)]
    D, O = Store(out / "data"), Store(out / "odds")
    day = dt.date(2021, 6, 5); res = {}; exo = {}; n_r = 0
    while day <= dt.date(2025, 12, 28):
        if day.weekday() == 5 and rng.random() < 0.55:
            ds = day.strftime("%Y%m%d"); races = {}; ex = {}
            for jcd in rng.sample(list(VEN), 2):
                for rno in range(1, 13):
                    n = rng.randint(8, 16); field = rng.sample(horses, n)
                    surface = rng.choice(["芝", "ダート"]); dist = rng.choice([1200, 1400, 1600, 1800, 2000, 2400])
                    js = rng.sample(jockeys, n)
                    s = np.array([h["ab"] + j["sk"] for h, j in zip(field, js)])
                    p = np.exp(s) / np.exp(s).sum(); win = np.round(0.8 / p, 1).clip(1.1, 999.9)
                    order = list(nrng.choice(n, n, replace=False, p=p))   # 着順（架空）
                    rid = f"{ds}-{jcd}-{rno:02d}"; post = f"{9 + rno // 2:02d}:{(rno % 2) * 30 + 5:02d}"
                    runners = []
                    for k in range(n):
                        h, j = field[k], js[k]; pos = order.index(k) + 1
                        runners.append({"pos": pos, "pos_text": str(pos), "waku": min(8, k * 8 // n + 1), "no": k + 1, "name": h["name"], "hid": h["hid"],
                                        "sexage": f"{h['sex']}{rng.randint(2, 7)}", "weight": float(rng.choice([54, 55, 56, 57, 58])), "jockey": j["name"], "jid": j["jid"],
                                        "time": f"1:{rng.randint(10, 59)}.{rng.randint(0, 9)}", "margin": None, "corner": None, "f3": None,
                                        "body": rng.randint(420, 540), "body_diff": rng.randint(-10, 10), "trainer": rng.choice(trainers), "pop": int(np.argsort(np.argsort(win))[k]) + 1})
                    top = [order[0] + 1, order[1] + 1, order[2] + 1]
                    pay = {"単勝": [{"combo": str(top[0]), "yen": int(win[top[0] - 1] * 100), "pop": 1}],
                           "複勝": [{"combo": str(x), "yen": 150, "pop": 1} for x in top],
                           "3連複": [{"combo": "-".join(map(str, sorted(top))), "yen": rng.randint(500, 90000), "pop": 1}],
                           "3連単": [{"combo": "-".join(map(str, top)), "yen": rng.randint(2000, 500000), "pop": 1}]}
                    races[rid] = {"date": ds, "post": post, "weather": "晴", "surface": surface, "going": "良", "rno": rno, "name": "架空のレース", "age": "3歳以上",
                                  "cls": rng.choice(["1勝クラス", "2勝クラス", "未勝利", "オープン"]), "rule": "", "wcond": "", "distance": dist, "course_detail": "",
                                  "runners": runners, "n": n, "laps": None, "last": None, "corners": {}, "pay": pay, "odds_cname": "", "card_cname": "", "id": rid,
                                  "jcd": jcd, "venue": VEN[jcd], "kai": 1, "day": 1,
                                  "odds_final": {str(k + 1): {"win": float(win[k]), "pmin": 1.1, "pmax": 3.0, "body": runners[k]["body"], "body_diff": runners[k]["body_diff"]} for k in range(n)}}
                    P = list(itertools.permutations(range(n), 3)); C = list(itertools.combinations(range(n), 3))
                    tri = np.array([min(4294967, max(11, int(10 * 0.75 / (p[a] * p[b] / (1 - p[a]) * p[c] / (1 - p[a] - p[b]))))) for a, b, c in P], dtype="<u4")
                    trio = np.array([min(4294967, max(11, int(10 * 0.75 / sum(p[x] * p[y] / (1 - p[x]) * p[z] / (1 - p[x] - p[y]) for x, y, z in itertools.permutations(cc))))) for cc in C], dtype="<u4")
                    ex[rid] = {"nos": list(range(1, n + 1)), "trio": base64.b64encode(trio.tobytes()).decode(), "tri": base64.b64encode(tri.tobytes()).decode(), "n_trio": len(C), "n_tri": len(P)}
                    n_r += 1
            res[ds] = races; exo[ds] = ex
        day += dt.timedelta(days=1)
    for ds, rs in res.items():
        D.write(f"results/{ds}.json", {"date": ds, "races": rs})
        O.write(f"exotic/{ds}.json", {"date": ds, "races": exo[ds]})
    cards = [{"no": k + 1, "waku": k * 8 // 14 + 1, "name": h["name"], "hid": h["hid"], "jockey": j["name"], "jid": j["jid"], "sexage": f"{h['sex']}{rng.randint(2, 7)}",
              "weight": float(rng.choice([54, 55, 56, 57])), "trainer": rng.choice(trainers)}
             for _ in range(40) for k, (h, j) in enumerate(zip(rng.sample(horses, 14), rng.sample(jockeys, 14)))]
    (out / "cards_synth.json").write_text(json.dumps([cards[i:i + 14] for i in range(0, len(cards), 14)], ensure_ascii=False))
    (out / "README_SYNTHETIC.md").write_text(f"# 架空データ（実在のものを含まない）\n\n種 {seed}、{len(res)}日、{n_r}レース。gen_synth.py で作った。試験用の合言葉で暗号化。\n")
    print(len(res), "日", n_r, "レース")


if __name__ == "__main__":
    main()
