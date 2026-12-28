
from simulation.sumo_env import SumoEnv

from simulation.sumo_env import SumoEnv

env = SumoEnv()

state, info = env.reset()

print("Initial state shape:", state.shape)
print("Observation space:", env.observation_space)

for i in range(10):
    action = 1 if i % 2 == 0 else 0

    state, reward, terminated, truncated, info = env.step(action)

    print(
        "Step:", i,
        "Reward:", reward,
        "Queue:", info["total_queue"],
        "Phase:", info["signal_phase"],
        "Avg Queue:", info["avg_queue"],
        "Avg Waiting:", info["avg_waiting"],
        "Avg Time Loss:", info["avg_time_loss"],
        "Throughput:", info["throughput"]
    )

    if terminated or truncated:
        break

env.close()
