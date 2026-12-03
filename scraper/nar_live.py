"""地方競馬：締切前オッズの記録（お金は賭けない。データを溜めるだけ）。

1分ごとに呼ぶ。今日のレース一覧（地方競馬情報サイト）から各レースの発走時刻を読み、
発走10分前・5分前・2分前のそれぞれ最初の1回だけ、単勝・3連複・3連単のオッズを取る。ばんえい（帯広）は除く。
保存：nar ブランチ enc/live/YYYYMMDD.json（暗号化・gzip）
  {"races": {"YYYYMMDD-場コード-RR": {"venue","rno","post","n","snaps": {"10": {"at","mins","nos","win":{馬番:オッズ},"trio","tri"}}}}}
  trio・tri は odds_codec.pack（馬番昇順の全組、オッズ×10）。確定オッズは公式配布（nar.py）で別に取っている。
アクセスは1.1秒に1回以上あけ、1分の中で取りきれない分は次の分に回す。
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
import odds_codec  # noqa: E402
from store import Store  # noqa: E402

BASE = "https://www.keiba.go.jp/KeibaWeb/TodayRaceInfo/"
UA = "Mozilla/5.0 (keiyomi research; contact via GitHub nextroad11/keiyomi)"
JST = dt.timezone(dt.timedelta(hours=9))
TARGETS = (10, 5, 2)
BUDGET = 50  # 1回の呼び出しで使う秒数


class Get:
    def __init__(self):
        self.s = requests.Session(); self.s.headers.update({"User-Agent": UA}); self.last = 0.0; self.count = 0

    def __call__(self, path):
        for i in range(2):
            time.sleep(max(0, 1.1 - (time.time() - self.last)))
            self.last = time.time(); self.count += 1
            try:
                r = self.s.get(BASE + path, timeout=30)
                if r.status_code == 200:
                    r.encoding = "utf-8"
                    return r.text
            except requests.RequestException:
                pass
            time.sleep(2)
        return None


def clean(t):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def venues(g, date):
    html = g("TodayRaceInfoTop") or ""
    ds = f"{date[:4]}%2F{date[4:6]}%2F{date[6:]}"
    out = {}
    for m in re.finditer(rf'RaceList\?k_raceDate={ds}&(?:amp;)?k_babaCode=(\d+)">\s*([^<\s]+)', html):
        if "帯広" not in m.group(2):
            out[m.group(1)] = m.group(2)
    return out


def race_list(g, date, code):
    ds = f"{date[:4]}%2F{date[4:6]}%2F{date[6:]}"
    html = g(f"RaceList?k_raceDate={ds}&k_babaCode={code}") or ""
    out = []
    for row in re.findall(r'<tr class="data">(.*?)</tr>', html, re.S):
        tds = [clean(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(tds) < 9:
            continue
        r = re.match(r"(\d+)R", tds[0]); p = re.match(r"(\d{1,2}):(\d{2})", tds[1])
        if r and p:
            out.append({"rno": int(r.group(1)), "post": f"{int(p.group(1)):02d}:{p.group(2)}", "n": int(tds[8]) if tds[8].isdigit() else None})
    return out


def parse_win(html):
    win = {}
    body = html.split("<tbody>", 1)[-1]
    for row in re.findall(r"<tr>(.*?)</tr>", body, re.S):
        tds = [clean(x) for x in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if len(tds) >= 4 and tds[1].isdigit():
            try:
                win[int(tds[1])] = float(tds[3])
            except ValueError:
                pass
    return win


def parse_combo(html):
    out = {}
    for a, o in re.findall(r"<td[^>]*>\s*(\d+-\d+-\d+)\s*</td>\s*<td[^>]*>\s*([\d.]+)\s*</td>", html):
        out[tuple(int(x) for x in a.split("-"))] = float(o)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="nar")
    a = ap.parse_args()
    t0 = time.time(); now = dt.datetime.now(JST); date = now.strftime("%Y%m%d")
    S = Store(Path(a.out)); g = Get()
    L = S.read(f"live/{date}.json", {"date": date, "races": {}, "list_at": None})
    # レース一覧は30分ごとに読み直す（発走時刻の変更があるため）
    if not L.get("list_at") or (now - dt.datetime.fromisoformat(L["list_at"])).total_seconds() > 1800:
        for code, name in venues(g, date).items():
            for r in race_list(g, date, code):
                rid = f"{date}-{int(code):02d}-{r['rno']:02d}"
                L["races"].setdefault(rid, {"venue": name, "code": code, "rno": r["rno"], "snaps": {}}).update(post=r["post"], n=r["n"])
        L["list_at"] = now.isoformat(timespec="seconds")
        print("レース", len(L["races"]), flush=True)
    changed = False
    ds = f"{date[:4]}%2F{date[4:6]}%2F{date[6:]}"
    for rid, r in sorted(L["races"].items(), key=lambda kv: kv[1].get("post") or "99"):
        if time.time() - t0 > BUDGET:
            break
        post = dt.datetime.strptime(date + r["post"], "%Y%m%d%H:%M").replace(tzinfo=JST)
        mins = (post - dt.datetime.now(JST)).total_seconds() / 60
        due = [t for t in TARGETS if mins <= t + 0.2 and mins > t - 1.5 and str(t) not in r["snaps"]]
        if not due:
            continue
        q = f"?k_raceDate={ds}&k_raceNo={r['rno']}&k_babaCode={r['code']}"
        w = g("OddsTanFuku" + q); f3 = g("Odds3LenFuku" + q); t3 = g("Odds3LenTan" + q)
        if not w:
            continue
        win = parse_win(w); nos = sorted(win)
        snap = {"at": dt.datetime.now(JST).isoformat(timespec="seconds"), "mins": round(mins, 1), "nos": nos, "win": {str(k): v for k, v in win.items()}}
        if f3:
            snap["trio"] = odds_codec.pack(nos, {tuple(sorted(k)): v for k, v in parse_combo(f3).items()}, False)
        if t3:
            snap["tri"] = odds_codec.pack(nos, parse_combo(t3), True)
        r["snaps"][str(due[0])] = snap; changed = True
        print(rid, r["venue"], f"{r['rno']}R", f"{mins:.1f}分前", len(nos), "頭", flush=True)
    if changed or L.get("list_at") == now.isoformat(timespec="seconds"):
        S.write(f"live/{date}.json", L, gz=True)
    print(f"アクセス {g.count}回 {time.time()-t0:.0f}秒")


if __name__ == "__main__":
    main()
