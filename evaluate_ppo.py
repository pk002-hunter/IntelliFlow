from stable_baselines3 import PPO
from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize
from simulation.sumo_env import SumoEnv
normalizer = VecNormalize.load("vecnormalize_v5.pkl", DummyVecEnv([lambda: SumoEnv()]))

normalizer.training = False
normalizer.norm_reward = False

model = PPO.load("ppo_traffic_v5")
def evaluate_seeds(adaptive, seeds=(42, 43, 44, 45, 46)):
    runs = [evaluate(adaptive, seed=s) for s in seeds]
    return {k: sum(r[k] for r in runs) / len(runs) for k in runs[0]}
def evaluate(adaptive, seed=42):

    env = SumoEnv(adaptive=adaptive)

    try:
        obs, info = env.reset(seed=seed)
        
        queue_sum = 0
        max_edge_queue_sum = 0.0
        waiting_sum = 0
        time_loss_sum = 0
        pending_sum = 0.0
        pending_end = 0.0
        co2_sum = 0.0
        amb_stopped_sum = 0.0
        throughput_sum = 0
        steps = 0
        queue_reward_sum = 0
        waiting_reward_sum = 0
        time_loss_reward_sum = 0
        fairness_reward_sum = 0.0
        co2_reward_sum = 0.0
        ambulance_reward_sum = 0.0
        speed_sum = 0
        starvation_sum = 0
        requested_switches = 0
        forced_switches = 0
        total_switches = 0
        phase0_switches = 0
        phase2_switches = 0
        phase0_duration = 0.0
        phase2_duration = 0.0
        prev_green_phase = None
        actual_switches = 0
        while True:

            if adaptive:
                normalized_obs = normalizer.normalize_obs(obs)
                action, _ = model.predict(normalized_obs, deterministic=True)

            else:
                action = 0

            obs, reward, terminated, truncated, info = env.step(action)
            current_phase = info["signal_phase"]
            if current_phase in [0, 2]:
                if prev_green_phase is not None and current_phase != prev_green_phase:
                    actual_switches += 1
                prev_green_phase = current_phase
            queue_reward_sum += info["queue_reward"]
            waiting_reward_sum += info["waiting_reward"]
            time_loss_reward_sum += info["time_loss_reward"]
            fairness_reward_sum += info["fairness_reward"]
            co2_reward_sum += info["co2_reward"]
            ambulance_reward_sum += info["ambulance_reward"]
            queue_sum += info["avg_queue"]
            max_edge_queue_sum += info["avg_max_edge_queue"]
            waiting_sum += info["avg_waiting"]
            time_loss_sum += info["avg_time_loss"]
            pending_sum += info["avg_pending"]
            pending_end = info["pending_end"]
            co2_sum += info["avg_co2"]
            amb_stopped_sum += info["amb_stopped_s"]
            throughput_sum += info["throughput"]
            speed_sum += info["speed_score"]
            starvation_sum += info["starvation_count"]
            requested_switches += info.get("requested_switches", 0)
            forced_switches += info.get("forced_switches", 0)
            total_switches += info.get("total_switches", 0)
            steps += 1
            phase0_switches += info["phase0_switches"]
            phase2_switches += info["phase2_switches"]

            phase0_duration += info["phase0_green_duration"]
            phase2_duration += info["phase2_green_duration"]

            if terminated or truncated:
                break

        return {
            "average_queue": queue_sum / steps,
            "avg_max_edge_queue": max_edge_queue_sum / steps,
            "average_waiting": waiting_sum / steps,
            "average_time_loss": time_loss_sum / steps,
            "avg_pending": pending_sum / steps,
            "pending_end": pending_end,
            "avg_co2_per_s": co2_sum / steps,
            "amb_stopped_s": amb_stopped_sum,
            "throughput": throughput_sum,
            "steps": steps,
            "queue_reward": queue_reward_sum / steps,
            "waiting_reward": waiting_reward_sum / steps,
            "time_loss_reward": time_loss_reward_sum / steps,
            "fairness_reward": fairness_reward_sum / steps,
            "co2_reward": co2_reward_sum / steps,
            "ambulance_reward": ambulance_reward_sum / steps,
            "average_speed_score": speed_sum / steps,
            "average_starvation": starvation_sum / steps,
            "requested_switches": requested_switches,
            "forced_switches": forced_switches,
            "total_switches": total_switches,
            "phase0_switches": phase0_switches,
            "phase2_switches": phase2_switches,
            "avg_phase0_green": phase0_duration / phase0_switches if phase0_switches else 0,
            "avg_phase2_green": phase2_duration / phase2_switches if phase2_switches else 0,
            "actual_switches": actual_switches
        }

    finally:
        env.close()


print("\nEvaluating PPO...")
ppo_results = evaluate_seeds(adaptive=True)

print("\nEvaluating Fixed-Time...")
fixed_results = evaluate_seeds(adaptive=False)


print("\n========== FINAL COMPARISON ==========")

for metric in ppo_results:
    print(
        f"{metric:20} "
        f"PPO: {ppo_results[metric]:.3f} | "
        f"Fixed: {fixed_results[metric]:.3f}"
    )