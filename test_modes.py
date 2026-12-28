from simulation.sumo_env import SumoEnv

for mode in [True, False]:

    print("\nAdaptive mode:", mode)

    env = SumoEnv(adaptive=mode)

    try:
        obs, info = env.reset(seed=42)

        for i in range(20):
            obs, reward, terminated, truncated, info = env.step(0)

            print(
                f"Step: {i+1}, "
                f"Time: {(i+1)*5}, "
                f"Phase: {info['signal_phase']}, "
                f"Queue: {info['total_queue']}"
            )

            if terminated or truncated:
                break

    finally:
        env.close()