"""
Multi-Agent PPO (MAPPO) Training & Corridor Comparison Pipeline.
Coordinates Kusumkhera <-> Mukhani <-> Tikonia simultaneously to eliminate downstream spillback.
Compares: Static Fixed Spine vs. Single-Agent Mukhani Only vs. 3-Agent Coordinated MAPPO.
"""
import os
import sys
import argparse
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from typing import Optional

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from src.environment.marl_corridor_env import make_marl_env
from src.environment.sumo_env import make_env


def train_marl_corridor(
    total_timesteps: int = 15000,
    max_steps_per_ep: int = 1800,
    seed: int = 42,
    gui: bool = False,
):
    """Trains a centralized-observation MAPPO policy across Kusumkhera, Mukhani & Tikonia."""
    save_dir = os.path.join(PROJECT_ROOT, "results", "models", "ppo", "haldwani_marl")
    log_dir = os.path.join(PROJECT_ROOT, "results", "logs", "ppo", "haldwani_marl")
    os.makedirs(save_dir, exist_ok=True)
    os.makedirs(log_dir, exist_ok=True)

    print("\n========================================================")
    print("  IntelliFlow MAPPO Training: Haldwani 3-Junction Spine")
    print("  Coordinated Nodes: Kusumkhera <-> Mukhani <-> Tikonia")
    print(f"  Timesteps: {total_timesteps} | Seed: {seed}")
    print("========================================================\n")

    train_env = make_marl_env(gui=gui, max_steps=max_steps_per_ep, delta_time=5)

    model = PPO(
        policy="MlpPolicy",
        env=train_env,
        learning_rate=5e-4,
        n_steps=256,
        batch_size=64,
        n_epochs=10,
        gamma=0.98,
        gae_lambda=0.95,
        clip_range=0.2,
        ent_coef=0.03,
        vf_coef=0.5,
        max_grad_norm=0.5,
        verbose=1,
        seed=seed,
        tensorboard_log=log_dir,
        policy_kwargs=dict(net_arch=dict(pi=[64, 64], vf=[64, 64])),
    )

    ckpt_cb = CheckpointCallback(
        save_freq=max(1000, total_timesteps // 4),
        save_path=save_dir,
        name_prefix="mappo_ckpt",
    )

    try:
        model.learn(total_timesteps=total_timesteps, callback=ckpt_cb, progress_bar=False)
    finally:
        train_env.close()

    final_path = os.path.join(save_dir, "mappo_corridor_final.zip")
    model.save(final_path)
    print(f"\nSaved coordinated MAPPO policy to: {final_path}")

    evaluate_corridor_controllers(model, max_steps=1800)
    return model


def _run_marl_eval_episode(action_fn, label: str, max_steps: int = 1800, seed: int = 123) -> pd.DataFrame:
    """Runs one deterministic corridor evaluation episode on haldwani_full."""
    env = make_marl_env(max_steps=max_steps, delta_time=5, gui=False)
    records = []
    try:
        obs, _ = env.reset(seed=seed)
        terminated = False
        step_idx = 0
        while not terminated:
            action = action_fn(obs, step_idx, env)
            obs, reward, terminated, truncated, info = env.step(action)
            step_idx += 1
            sim_time = info["sim_step"]
            if sim_time % 10 == 0 or terminated:
                records.append({
                    "step": sim_time,
                    "controller": label,
                    "halting_vehicles": info["total_halting"],
                    "kusumkhera_halting": info["kusumkhera_halting"],
                    "mukhani_halting": info["mukhani_halting"],
                    "tikonia_halting": info["tikonia_halting"],
                    "mean_speed": info["mean_speed"],
                    "mean_speed_kmh": info["mean_speed"] * 3.6,
                    "green_wave_alignment": info["green_wave_alignment"],
                    "co2_emissions": info["co2_emissions"],
                    "reward": reward,
                })
    finally:
        env.close()
    return pd.DataFrame(records)


def evaluate_corridor_controllers(marl_model: Optional[PPO] = None, max_steps: int = 1800):
    """
    Compares 3 Spine Strategies on haldwani.sumocfg:
      1. Uncoordinated Static Spine (40s/40s cycles offset out of sync)
      2. Single-Agent Mukhani Only (AI at Mukhani; Kusumkhera & Tikonia static)
      3. Coordinated 3-Agent MAPPO (Kusumkhera <-> Mukhani <-> Tikonia joint control)
    """
    metrics_dir = os.path.join(PROJECT_ROOT, "results", "metrics")
    plots_dir = os.path.join(PROJECT_ROOT, "results", "plots")
    os.makedirs(metrics_dir, exist_ok=True)
    os.makedirs(plots_dir, exist_ok=True)

    if marl_model is None:
        marl_path = os.path.join(PROJECT_ROOT, "results", "models", "ppo", "haldwani_marl", "mappo_corridor_final.zip")
        marl_model = PPO.load(marl_path)

    # Locate best Single-Agent Mukhani model for fair comparison
    single_candidates = [
        os.path.join(PROJECT_ROOT, "results", "models", "ppo", "intelliflow_ppo_haldwani_v2.zip"),
        os.path.join(PROJECT_ROOT, "results", "models", "ppo", "mukhani", "ppo_final.zip"),
        os.path.join(PROJECT_ROOT, "results", "models", "ppo", "ppo_final.zip"),
    ]
    single_path = next((p for p in single_candidates if os.path.exists(p)), None)
    single_model = PPO.load(single_path) if single_path else None

    print("\n--- Benchmarking Spine Coordination Strategies (haldwani_full) ---")

    # 1. Static Uncoordinated Spine (independent cycles)
    def static_policy(_obs, step_idx, _env):
        a0 = 1 if (step_idx // 8) % 2 == 0 else 0
        a1 = 1 if ((step_idx + 4) // 8) % 2 == 0 else 0
        a2 = 1 if ((step_idx + 2) // 8) % 2 == 0 else 0
        return [a0, a1, a2]

    df_static = _run_marl_eval_episode(static_policy, "Static Uncoordinated Spine", max_steps=max_steps)

    # 2. Single-Agent Mukhani Only (Mukhani slices lanes [8:18] -> 40 + 3 dims = 43D)
    def single_mukhani_policy(obs, step_idx, _env):
        a0 = 1 if (step_idx // 8) % 2 == 0 else 0
        a2 = 1 if ((step_idx + 2) // 8) % 2 == 0 else 0
        if single_model is not None:
            mukhani_lanes = obs[32:72]  # Mukhani 10 lanes * 4 features
            mukhani_tls = obs[119:122]  # Mukhani phase state (3 dims)
            mukhani_obs = np.concatenate([mukhani_lanes, mukhani_tls]).astype(np.float32)
            raw_act, _ = single_model.predict(mukhani_obs, deterministic=True)
            a1 = int(raw_act) % 2  # Single-agent SUMO env: 0=NS Green, 1=EW Green (matches MAPPO)
        else:
            a1 = 1
        return [a0, a1, a2]

    df_single = _run_marl_eval_episode(single_mukhani_policy, "Single-Agent PPO (Mukhani Only)", max_steps=max_steps)

    # 3. Coordinated 3-Agent MAPPO
    def mappo_policy(obs, _step_idx, _env):
        act, _ = marl_model.predict(obs, deterministic=True)
        return act

    df_mappo = _run_marl_eval_episode(mappo_policy, "Coordinated 3-Agent MAPPO (Spine)", max_steps=max_steps)
    df_mappo.to_csv(os.path.join(metrics_dir, "ppo_haldwani_marl.csv"), index=False)

    summary_rows = []
    base_q = df_static["halting_vehicles"].mean()
    for df_ctrl in [df_static, df_single, df_mappo]:
        mean_q = df_ctrl["halting_vehicles"].mean()
        delta = ((base_q - mean_q) / max(1e-6, base_q)) * 100.0
        summary_rows.append({
            "Controller": df_ctrl["controller"].iloc[0],
            "Spine Mean Queue (vehs)": round(mean_q, 2),
            "Kusumkhera Mean Q": round(df_ctrl["kusumkhera_halting"].mean(), 2),
            "Mukhani Mean Q": round(df_ctrl["mukhani_halting"].mean(), 2),
            "Tikonia Mean Q": round(df_ctrl["tikonia_halting"].mean(), 2),
            "Max Spine Queue": int(df_ctrl["halting_vehicles"].max()),
            "Mean Speed (km/h)": round(df_ctrl["mean_speed_kmh"].mean(), 2),
            "EW Green-Wave Align (%)": round(df_ctrl["green_wave_alignment"].mean() * 100.0, 1),
            "Queue Reduction vs Static (%)": f"{delta:+.1f}%",
        })

    summary_df = pd.DataFrame(summary_rows)
    out_csv = os.path.join(metrics_dir, "marl_corridor_comparison.csv")
    summary_df.to_csv(out_csv, index=False)
    print("\n=== HALDWANI SPINE COORDINATION BENCHMARK ===")
    print(summary_df.to_string(index=False))

    # Plot comparative spine performance
    plt.style.use("seaborn-v0_8-whitegrid" if "seaborn-v0_8-whitegrid" in plt.style.available else "default")
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 5))

    for df_c, col in [
        (df_static, "#ef4444"),
        (df_single, "#f59e0b"),
        (df_mappo, "#10b981"),
    ]:
        lbl = df_c["controller"].iloc[0]
        ax1.plot(df_c["step"], df_c["halting_vehicles"], label=lbl, color=col, linewidth=2.0)

    ax1.set_title("Haldwani Spine Cumulative Queue (Kusumkhera + Mukhani + Tikonia)", fontsize=11, fontweight="bold")
    ax1.set_xlabel("Simulation Time (seconds)", fontsize=10)
    ax1.set_ylabel("Halting Vehicles Across 3 Junctions", fontsize=10)
    ax1.legend(fontsize=8.5)

    names = ["Kusumkhera", "Mukhani", "Tikonia"]
    x = np.arange(len(names))
    w = 0.25
    q_static = [df_static["kusumkhera_halting"].mean(), df_static["mukhani_halting"].mean(), df_static["tikonia_halting"].mean()]
    q_single = [df_single["kusumkhera_halting"].mean(), df_single["mukhani_halting"].mean(), df_single["tikonia_halting"].mean()]
    q_mappo = [df_mappo["kusumkhera_halting"].mean(), df_mappo["mukhani_halting"].mean(), df_mappo["tikonia_halting"].mean()]

    ax2.bar(x - w, q_static, w, label="Static Uncoordinated", color="#ef4444")
    ax2.bar(x, q_single, w, label="Single-Agent (Mukhani Only)", color="#f59e0b")
    ax2.bar(x + w, q_mappo, w, label="Coordinated MAPPO Spine", color="#10b981")
    ax2.set_xticks(x)
    ax2.set_xticklabels(names, fontsize=10, fontweight="bold")
    ax2.set_ylabel("Mean Junction Halting Queue (vehs)", fontsize=10)
    ax2.set_title("Per-Junction Queue Reduction via MAPPO Green Wave", fontsize=11, fontweight="bold")
    ax2.legend(fontsize=8.5)

    fig.tight_layout()
    plot_path = os.path.join(plots_dir, "marl_corridor_comparison.png")
    plt.savefig(plot_path, dpi=250)
    plt.close()
    print(f"Saved MARL comparison plot: {plot_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train & Evaluate MAPPO Haldwani Spine Coordinator")
    parser.add_argument("--timesteps", type=int, default=15000, help="Total training timesteps")
    parser.add_argument("--steps", type=int, default=1800, help="Simulation seconds per episode")
    parser.add_argument("--eval-only", action="store_true", help="Evaluate saved MAPPO model without training")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    if args.eval_only:
        evaluate_corridor_controllers(max_steps=args.steps)
    else:
        train_marl_corridor(total_timesteps=args.timesteps, max_steps_per_ep=args.steps, seed=args.seed)
