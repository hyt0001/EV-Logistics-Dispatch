import unittest


class TestNetworks(unittest.TestCase):
    def setUp(self) -> None:
        try:
            import torch  # noqa: F401
            self._torch_available = True
        except Exception:
            self._torch_available = False

    def test_actor_shapes(self) -> None:
        if not self._torch_available:
            self.skipTest("torch 未安装")
        import torch
        from nev_fleet_rl.agent.networks import Actor

        actor = Actor(state_dim=8, action_dim=10)
        x = torch.randn(4, 8)
        mu, sigma = actor(x)
        self.assertEqual(mu.shape, (4, 10))
        self.assertEqual(sigma.shape, (4, 10))
        self.assertTrue(torch.all(sigma > 0))
        self.assertTrue(torch.all(mu <= 1.0) and torch.all(mu >= -1.0))

    def test_critic_shapes(self) -> None:
        if not self._torch_available:
            self.skipTest("torch 未安装")
        import torch
        from nev_fleet_rl.agent.networks import Critic

        critic = Critic(state_dim=8)
        x = torch.randn(4, 8)
        v = critic(x)
        self.assertEqual(v.shape, (4, 1))


if __name__ == "__main__":
    unittest.main()

