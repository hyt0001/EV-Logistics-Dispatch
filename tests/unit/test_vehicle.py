import unittest

from nev_fleet_rl.env.map_manager import MapManager
from nev_fleet_rl.env.vehicle import Vehicle


class TestVehicle(unittest.TestCase):
    def setUp(self) -> None:
        self.map_manager = MapManager(
            {
                "map_width": 100.0,
                "map_height": 100.0,
                "grid_size": 10.0,
                "use_graphml": False,
                "steps_per_day": 288,
                "speed_m_per_step_offpeak": 10.0,
                "speed_m_per_step_peak": 10.0,
                "peak_periods": [(7, 9), (17, 19)],
            }
        )

    def test_move_reaches_target(self) -> None:
        v = Vehicle(vehicle_id=1, loc=(0.0, 0.0), max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v.status = Vehicle.STATUS_DISPATCH
        v.target_node = (30.0, 0.0)
        moved = v.move(dt=3, map_manager=self.map_manager)
        self.assertEqual(v.loc, (30.0, 0.0))
        self.assertEqual(v.status, Vehicle.STATUS_IDLE)
        self.assertAlmostEqual(v.battery, 70.0, places=6)
        self.assertAlmostEqual(moved, 30.0, places=6)

    def test_move_partial(self) -> None:
        v = Vehicle(vehicle_id=2, loc=(0.0, 0.0), max_battery=50.0, max_load=10.0, speed=5.0, energy_consumption=2.0)
        v.status = Vehicle.STATUS_DISPATCH
        v.target_node = (30.0, 0.0)
        moved = v.move(dt=2, map_manager=self.map_manager)
        # 未到达目标，loc 保持不变
        self.assertEqual(v.loc, (0.0, 0.0))
        self.assertEqual(v.status, Vehicle.STATUS_DISPATCH)
        self.assertAlmostEqual(v.battery, 30.0, places=6)
        self.assertAlmostEqual(moved, 10.0, places=6)

    def test_assign_task_and_path(self) -> None:
        v = Vehicle(vehicle_id=3, loc=0, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v.assign_task(task=None, path_to_pickup=[0, 1, 2])
        self.assertEqual(v.status, Vehicle.STATUS_PICKUP)
        self.assertEqual(v.target_node, 1)
        self.assertEqual(v.visual_path, [1, 2])

    def test_repr(self) -> None:
        v = Vehicle(vehicle_id=5, loc=1, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v.status = Vehicle.STATUS_CHARGING
        text = repr(v)
        self.assertIn("车05", text)
        self.assertIn("SOC", text)
        self.assertIn("状态 CHARGING", text)


if __name__ == "__main__":
    unittest.main()
