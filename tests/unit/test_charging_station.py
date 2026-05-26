import unittest

from nev_fleet_rl.env.charging_station import ChargingStation
from nev_fleet_rl.env.vehicle import Vehicle


class TestChargingStation(unittest.TestCase):
    def test_queue_and_charge(self) -> None:
        station = ChargingStation(station_id=1, loc=0, num_plugs=1, charge_speed=10.0)
        v1 = Vehicle(vehicle_id=1, loc=0, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)
        v2 = Vehicle(vehicle_id=2, loc=0, max_battery=100.0, max_load=10.0, speed=10.0, energy_consumption=1.0)

        v1.battery = 90.0
        v2.battery = 50.0

        station.join_queue(v1)
        station.join_queue(v2)

        self.assertEqual(v1.status, Vehicle.STATUS_CHARGING)
        self.assertEqual(v2.status, Vehicle.STATUS_CHARGING)

        # 第一步：v1 进入充电桩
        station.step(dt=1)
        self.assertIn(v1, station.charging_vehicles)

        # 第二步：v1 充满并离开，v2 补位
        station.step(dt=1)
        self.assertEqual(v1.status, Vehicle.STATUS_IDLE)
        self.assertIn(v2, station.charging_vehicles)

    def test_repr(self) -> None:
        station = ChargingStation(station_id=2, loc=(1.0, 2.0), num_plugs=2, charge_speed=5.0)
        text = repr(station)
        self.assertIn("站02", text)
        self.assertIn("位置", text)


if __name__ == "__main__":
    unittest.main()
