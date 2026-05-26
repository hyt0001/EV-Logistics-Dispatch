import unittest

import numpy as np


class TestPPO(unittest.TestCase):
    def setUp(self) -> None:
        try:
            import torch  # noqa: F401
            self._torch_available = True
        except Exception:
            self._torch_available = False

    def test_smoke_update(self) -> None:
        if not self._torch_available:
            self.skipTest("torch 未安装")
        from nev_fleet_rl.agent.ppo import PPOAgent

        config = {
            "gamma": 0.99,
            "lambda": 0.95,
            "eps": 0.2,
            "k_epochs": 2,
            "lr": 1e-3,
            "batch_size": 4,
            "entropy_coef": 0.01,
            "vf_coef": 0.5,
        }

        agent = PPOAgent(state_dim=8, action_dim=6, config=config)

        state = np.zeros((8,), dtype=np.float32)
        for _ in range(6):
            action, log_prob, value = agent.select_action(state)
            next_state = np.ones((8,), dtype=np.float32)
            reward = 1.0
            done = False
            agent.buffer.store(state, action, reward, next_state, log_prob, value, done)
            state = next_state

        agent.update()
        self.assertEqual(agent.buffer.size(), 0)


if __name__ == "__main__":
    unittest.main()

