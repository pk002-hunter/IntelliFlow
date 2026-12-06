"""
Unit & Integration Tests for the Multi-Agent Corridor (MARL) Environment.
Verifies simultaneous coordination across Kusumkhera, Mukhani, and Tikonia on haldwani_full.
"""
import os
import sys
import numpy as np

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from stable_baselines3.common.env_checker import check_env
from src.environment.marl_corridor_env import make_marl_env


def test_marl_corridor_env_compliance():
    """Verify HaldwaniSpineMAPPOEnv passes SB3 check_env and coordinates all 3 spine junctions."""
    env = make_marl_env(max_steps=60, delta_time=5, gui=False)
    try:
        check_env(env, warn=True)
        obs, info = env.reset(seed=77)
        assert obs.shape == (128,), f"Expected 128D obs vector, got {obs.shape}"
        assert obs.dtype == np.float32
        assert np.all(obs >= 0.0) and np.all(obs <= 1.0)

        # Step 1: hold EW corridor aligned [1, 1, 1]
        obs1, r1, term1, trunc1, info1 = env.step([1, 1, 1])
        assert obs1.shape == (128,)
        assert isinstance(r1, float)
        assert info1["green_wave_alignment"] == 1.0
        assert "tikonia_halting" in info1

        # Step 2: selectively switch Mukhani & Tikonia to NS while Kusumkhera stays EW
        obs2, r2, term2, trunc2, info2 = env.step([1, 0, 0])
        assert info2["switched_agents"] == 2
        assert info2["current_axes"] == [1, 0, 0]
    finally:
        env.close()
