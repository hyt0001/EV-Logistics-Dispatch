import unittest

from EV_Logistics_System.core.entities import Task

from nev_fleet_rl.env.map_manager import MapManager
from nev_fleet_rl.env.order_dispatcher import OrderDispatcher
from nev_fleet_rl.env.vehicle import Vehicle


class TestOrderDispatcher(unittest.TestCase):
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

    def test_dispatch_greedy_fallback(self) -> None:
        dispatcher = OrderDispatcher(self.map_manager, soc_min=0.15, use_hungarian=False)

        v1 = Vehicle(vehicle_id=1, loc=0, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v2 = Vehicle(vehicle_id=2, loc=11, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v1.status = Vehicle.STATUS_IDLE
        v2.status = Vehicle.STATUS_IDLE

        o1 = Task(task_id=1, create_time=0, location=0, delivery_node_id=0, weight=1.0)
        o2 = Task(task_id=2, create_time=0, location=11, delivery_node_id=0, weight=1.0)

        macro_action = [0.0] * self.map_manager.num_grids

        assignments = dispatcher.dispatch(macro_action, [v1, v2], [o1, o2])
        self.assertEqual(len(assignments), 2)
        self.assertEqual(assignments[v1.id].id, o1.id)
        self.assertEqual(assignments[v2.id].id, o2.id)

    def test_dispatch_filters_low_soc(self) -> None:
        dispatcher = OrderDispatcher(self.map_manager, soc_min=0.15, use_hungarian=False)

        v1 = Vehicle(vehicle_id=1, loc=0, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v1.status = Vehicle.STATUS_IDLE
        v1.battery = 10.0  # SOC=0.10 < 0.15

        o1 = Task(task_id=1, create_time=0, location=0, delivery_node_id=0, weight=1.0)
        assignments = dispatcher.dispatch([0.0] * self.map_manager.num_grids, [v1], [o1])
        self.assertEqual(assignments, {})


if __name__ == "__main__":
    unittest.main()

