import unittest

import numpy as np

from nev_fleet_rl.env.nev_env import FleetEnv


class TestFleetEnv(unittest.TestCase):
    def test_reset_and_step(self) -> None:
        env = FleetEnv(
            {
                "map_width": 100.0,
                "map_height": 100.0,
                "grid_size": 10.0,
                "use_graphml": False,
                "num_vehicles": 3,
                "num_stations": 1,
                "battery_capacity": 100.0,
                "max_load": 10.0,
                "speed": 10.0,
                "energy_consumption": 0.5,
                "charging_speed": 5.0,
                "task_generation_prob": 1.0,
                "soc_charge_threshold": 0.2,
                "max_time": 20,
                "dt": 5,
                "state_dim": 8,
            }
        )

        obs = env.reset()
        if isinstance(obs, tuple):
            obs = obs[0]
        self.assertEqual(obs.shape[0], 8)

        action = np.zeros((env.action_dim,), dtype=np.float32)
        step_out = env.step(action)
        if len(step_out) == 5:
            obs, reward, done, truncated, info = step_out
        else:
            obs, reward, done, info = step_out
        self.assertEqual(obs.shape[0], 8)
        self.assertIsInstance(reward, float)


if __name__ == "__main__":
    unittest.main()
