import os
import unittest

from nev_fleet_rl.env.map_manager import MapManager


class TestMapManagerGrid(unittest.TestCase):
    def setUp(self) -> None:
        self.mm = MapManager(
            {
                "map_width": 100.0,
                "map_height": 100.0,
                "grid_size": 10.0,
                "use_graphml": False,
                "steps_per_day": 288,
                "speed_m_per_step_offpeak": 30.0,
                "speed_m_per_step_peak": 20.0,
                "peak_periods": [(7.0, 9.0), (17.0, 19.0)],
            }
        )

    def test_get_grid_id_basic(self) -> None:
        self.assertEqual(self.mm.get_grid_id((0.0, 0.0)), 0)
        self.assertEqual(self.mm.get_grid_id((9.9, 0.0)), 0)
        self.assertEqual(self.mm.get_grid_id((10.0, 0.0)), 1)
        self.assertEqual(self.mm.get_grid_id((99.9, 0.0)), 9)
        self.assertEqual(self.mm.get_grid_id((0.0, 99.9)), 90)

    def test_get_grid_id_clamp_upper_bound(self) -> None:
        # 允许输入恰好等于上界，应被裁剪到最后一个网格
        self.assertEqual(self.mm.get_grid_id((100.0, 100.0)), 99)

    def test_distance_fallback_euclidean(self) -> None:
        # loc 支持 grid_id 与 (x,y)
        d1 = self.mm.get_distance((0.0, 0.0), (3.0, 4.0))
        self.assertAlmostEqual(d1, 5.0, places=6)

        # grid 0 center=(5,5), grid 11 center=(15,15)
        d2 = self.mm.get_distance(0, 11)
        self.assertAlmostEqual(d2, (200.0) ** 0.5, places=6)

    def test_eta_uses_speed_profile(self) -> None:
        dist = 300.0
        # 让 distance 固定：用两个点欧氏距离 300
        eta_off = self.mm.get_eta((0.0, 0.0), (300.0, 0.0), time_step=0)
        self.assertAlmostEqual(eta_off, dist / 30.0, places=6)

        # 把 time_step 映射到 8:00 左右（288 步/天 -> 每步 5 分钟）
        step_8am = int(8 / 24 * 288)
        eta_peak = self.mm.get_eta((0.0, 0.0), (300.0, 0.0), time_step=step_8am)
        self.assertAlmostEqual(eta_peak, dist / 20.0, places=6)


class TestMapManagerGraphml(unittest.TestCase):
    def test_graphml_backend_if_available(self) -> None:
        path = "university_city_map.graphml"
        if not os.path.exists(path):
            self.skipTest("未找到 university_city_map.graphml，跳过 graphml 后端测试")

        mm = MapManager(
            {
                "map_width": 7000.0,
                "map_height": 7000.0,
                "grid_size": 500.0,
                "use_graphml": True,
                "graphml_path": path,
            }
        )

        d = mm.get_distance((1000.0, 1000.0), (2000.0, 2000.0))
        self.assertTrue(d > 0.0)

        path_nodes = mm.get_shortest_path_nodes((1000.0, 1000.0), (2000.0, 2000.0))
        self.assertIsInstance(path_nodes, list)


if __name__ == "__main__":
    unittest.main()

