"""
神经网络结构（Actor / Critic）。
"""

from __future__ import annotations

from typing import Tuple

import torch
import torch.nn as nn
import torch.nn.functional as F


class Actor(nn.Module):
    """
    Actor 网络：输出动作分布的均值与标准差。

    参数
    ----
    state_dim:
        状态维度。
    action_dim:
        动作维度（区域权重向量长度）。
    """

    def __init__(self, state_dim: int, action_dim: int) -> None:
        super().__init__()
        if state_dim <= 0 or action_dim <= 0:
            raise ValueError("state_dim 和 action_dim 必须为正整数")

        self.net = nn.Sequential(
            nn.Linear(state_dim, 256),
            nn.ReLU(),
            nn.Linear(256, 128),
            nn.ReLU(),
        )
        self.mu_head = nn.Linear(128, action_dim)
        self.sigma_head = nn.Linear(128, action_dim)

    def forward(self, state: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor]:
        """
        前向计算。

        返回
        ----
        mu:
            均值（动作被限制在 [-1, 1]）。
        sigma:
            标准差（softplus + 1e-5，确保为正）。
        """
        x = self.net(state)
        mu = torch.tanh(self.mu_head(x))
        sigma = F.softplus(self.sigma_head(x)) + 1e-5
        return mu, sigma


class Critic(nn.Module):
    """
    Critic 网络：输出状态价值 V(s)。

    参数
    ----
    state_dim:
        状态维度。
    """

    def __init__(self, state_dim: int) -> None:
        super().__init__()
        if state_dim <= 0:
            raise ValueError("state_dim 必须为正整数")

        self.net = nn.Sequential(
            nn.Linear(state_dim, 256),
            nn.ReLU(),
            nn.Linear(256, 1),
        )

    def forward(self, state: torch.Tensor) -> torch.Tensor:
        """
        前向计算，输出状态价值。
        """
        return self.net(state)

