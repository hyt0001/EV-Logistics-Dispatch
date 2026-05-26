"""
PPO 算法实现（PPO-Clip）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np
import torch
import torch.nn.functional as F
from torch.distributions import Normal

from .networks import Actor, Critic


@dataclass
class RolloutBatch:
    states: torch.Tensor
    actions: torch.Tensor
    rewards: torch.Tensor
    next_states: torch.Tensor
    log_probs: torch.Tensor
    values: torch.Tensor
    dones: torch.Tensor


class RolloutBuffer:
    """
    简易回放缓冲区（按时间顺序存储）。
    """

    def __init__(self) -> None:
        self.clear()

    def clear(self) -> None:
        self.states: List[np.ndarray] = []
        self.actions: List[np.ndarray] = []
        self.rewards: List[float] = []
        self.next_states: List[np.ndarray] = []
        self.log_probs: List[torch.Tensor] = []
        self.values: List[torch.Tensor] = []
        self.dones: List[bool] = []

    def store(
        self,
        state: np.ndarray,
        action: np.ndarray,
        reward: float,
        next_state: np.ndarray,
        log_prob: torch.Tensor,
        value: torch.Tensor,
        done: bool,
    ) -> None:
        self.states.append(np.array(state, dtype=np.float32))
        self.actions.append(np.array(action, dtype=np.float32))
        self.rewards.append(float(reward))
        self.next_states.append(np.array(next_state, dtype=np.float32))
        self.log_probs.append(log_prob.detach())
        self.values.append(value.detach())
        self.dones.append(bool(done))

    def size(self) -> int:
        return len(self.states)

    def get_data(self, device: torch.device) -> RolloutBatch:
        states = torch.tensor(np.array(self.states), dtype=torch.float32, device=device)
        actions = torch.tensor(np.array(self.actions), dtype=torch.float32, device=device)
        rewards = torch.tensor(np.array(self.rewards), dtype=torch.float32, device=device)
        next_states = torch.tensor(np.array(self.next_states), dtype=torch.float32, device=device)
        log_probs = torch.stack(self.log_probs).to(device)
        values = torch.stack(self.values).to(device)
        dones = torch.tensor(np.array(self.dones), dtype=torch.float32, device=device)
        return RolloutBatch(states, actions, rewards, next_states, log_probs, values, dones)


class PPOAgent:
    """
    PPO-Clip Agent。
    """

    def __init__(self, state_dim: int, action_dim: int, config: dict):
        self.actor = Actor(state_dim, action_dim)
        self.critic = Critic(state_dim)

        self.gamma = float(config["gamma"])
        self.gae_lambda = float(config["lambda"])
        self.eps_clip = float(config["eps"])
        self.k_epochs = int(config["k_epochs"])
        self.lr = float(config["lr"])
        self.batch_size = int(config["batch_size"])
        self.entropy_coef = float(config.get("entropy_coef", 0.01))
        self.vf_coef = float(config.get("vf_coef", 0.5))

        self.device = torch.device("cpu")
        self.actor.to(self.device)
        self.critic.to(self.device)

        self.optimizer = torch.optim.Adam(
            list(self.actor.parameters()) + list(self.critic.parameters()), lr=self.lr
        )

        self.buffer = RolloutBuffer()

    def select_action(self, state):
        """
        输出动作、log_prob 与 value。

        兼容 gymnasium：state 可能是 (obs, info)。
        """
        if isinstance(state, tuple):
            state = state[0]

        state_t = torch.tensor(state, dtype=torch.float32, device=self.device)
        if state_t.dim() == 1:
            state_t = state_t.unsqueeze(0)

        with torch.no_grad():
            mu, sigma = self.actor(state_t)
            dist = Normal(mu, sigma)
            action = dist.sample()
            log_prob = dist.log_prob(action).sum(-1)
            value = self.critic(state_t).squeeze(-1)

        action_np = action.squeeze(0).cpu().numpy()
        return action_np, log_prob.squeeze(0), value.squeeze(0)

    def update(self) -> None:
        if self.buffer.size() == 0:
            return

        batch = self.buffer.get_data(self.device)
        returns, advantages = self._compute_gae(batch.rewards, batch.values, batch.dones)
        advantages = (advantages - advantages.mean()) / (advantages.std() + 1e-8)

        n = batch.states.size(0)
        indices = np.arange(n)

        for _ in range(self.k_epochs):
            np.random.shuffle(indices)
            for start in range(0, n, self.batch_size):
                end = start + self.batch_size
                idx = indices[start:end]

                states = batch.states[idx]
                actions = batch.actions[idx]
                old_log_probs = batch.log_probs[idx]
                adv = advantages[idx]
                ret = returns[idx]

                mu, sigma = self.actor(states)
                dist = Normal(mu, sigma)
                new_log_probs = dist.log_prob(actions).sum(-1)
                entropy = dist.entropy().sum(-1)

                ratio = torch.exp(new_log_probs - old_log_probs)
                surr1 = ratio * adv
                surr2 = torch.clamp(ratio, 1.0 - self.eps_clip, 1.0 + self.eps_clip) * adv
                actor_loss = -torch.min(surr1, surr2).mean()

                values_pred = self.critic(states).squeeze(-1)
                critic_loss = F.mse_loss(values_pred, ret)

                loss = actor_loss + self.vf_coef * critic_loss - self.entropy_coef * entropy.mean()

                self.optimizer.zero_grad()
                loss.backward()
                self.optimizer.step()

        self.buffer.clear()

    def _compute_gae(
        self, rewards: torch.Tensor, values: torch.Tensor, dones: torch.Tensor
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        计算 GAE 与 Returns。
        """
        n = rewards.size(0)
        advantages = torch.zeros_like(rewards)
        returns = torch.zeros_like(rewards)

        next_adv = 0.0
        next_value = 0.0
        for t in reversed(range(n)):
            mask = 1.0 - dones[t]
            delta = rewards[t] + self.gamma * next_value * mask - values[t]
            adv = delta + self.gamma * self.gae_lambda * mask * next_adv
            advantages[t] = adv
            returns[t] = adv + values[t]
            next_adv = adv
            next_value = values[t]

        return returns.detach(), advantages.detach()

