"""未来データの混入がないことのテスト：
ある期間の終わり U より後のデータを消しても消さなくても、U までの特徴量が1つも変わらないこと。"""
import sys, pickle, unittest
import numpy as np
sys.path.insert(0, "/home/claude/keiyomi/research"); sys.path.insert(0, "/home/claude/keiyomi/model")
import feats, prod  # noqa: E402


class LeakTest(unittest.TestCase):
    def test_future_data_does_not_change_past_features(self):
        races = [r for r in pickle.load(open("/tmp/ten/races.pkl", "rb")) if r["date"] <= "20261113"]
        T, U = "20210531", "20220531"
        a = feats.build(races, T, U)
        b = feats.build(races, T, None)
        b = b[b.date <= U]
        a = a.set_index(["rid", "no"]).sort_index(); b = b.set_index(["rid", "no"]).sort_index()
        self.assertEqual(len(a), len(b))
        cols = ["logp_mkt"] + prod.Z + ["fig", "f3fig"]
        diff = np.nanmax(np.abs(a[cols].to_numpy(float) - b[cols].to_numpy(float)))
        self.assertTrue(diff == 0 or np.isnan(diff), f"最大の差 {diff}")


if __name__ == "__main__":
    unittest.main()
