from simulation.sumo_env import SumoEnv

env = SumoEnv()

try:
    obs, info = env.reset(seed=42)
    print("Environment started!")
    print("Observation shape:", obs.shape)

    for i in range(10):
        obs, reward, terminated, truncated, info = env.step(0)

        print(
            f"Step: {i+1}, "
            f"Reward: {reward:.3f}, "
            f"Queue: {info['total_queue']}"
        )

        if terminated or truncated:
            break

finally:
    env.close()