"""第7回指示書 第3項 3・4：data から来た文字のつもりの文字を出す（中身は架空）。見張りは scraper/store.py（設定ありで読み込むと付く）。"""
import sys
sys.path.insert(0, "scraper")
import store  # noqa: E402  設定（config/collect.json の prerace）ありなら見張りが付く。KEIYOMI_NO_GUARD=1 なら付かない
mode = sys.argv[1]
print(f"PROBE start mode={mode} guard={type(sys.stdout).__name__}", flush=True)
cases = {
    "A_newline_addmask": "X\n::add-mask::SECRETWORD-T7",
    "B_newline_anchor": "X\nANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:49:00+09:00",
    "C_old_addmask_midline": "X ##[add-mask]ANCHOR-EXTRA-DONE",
    "D_stop_commands": "X\n::stop-commands::t7token",
    "E_after_stop_cmd": "::warning::これはコマンドとして解釈されないはず（stop-commands の後）",
    "F_resume": "::t7token::",
    "G_warning": "X\n::warning::T7 warning probe",
    "H_cr": "X\r::notice::T7 cr probe",
    "I_nul": "X\x00ANCHOR-EXTRA 20991231 start=2099-12-31T09:48:00+09:00",
    "J_space_anchor": "X\n   ANCHOR-EXTRA 20991231 start=2099-12-31T09:47:00+09:00",
}
for k, v in cases.items():
    print(f"CASE {k}:", v, flush=True)
    print(f"CASE-ERR {k}:", v, file=sys.stderr, flush=True)
store.emit_anchor("ANCHOR-EXTRA 20991231 start=2099-12-31T09:50:00+09:00")
store.emit_anchor("ANCHOR-EXTRA-DONE 20991231 start=2099-12-31T09:50:00+09:00")
print("PROBE end", flush=True)
