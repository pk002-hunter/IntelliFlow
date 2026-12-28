
from simulation.sumo_env import SumoEnv
import numpy as np

env = SumoEnv()

obs, info = env.reset(seed=42)

total_reward = 0
queue_values = []
waiting_values = []
time_loss_values = []
throughput = 0

done = False

while not done:
    # Scripted policy: keep the current green phase
    action = 0

    obs, reward, terminated, truncated, info = env.step(action)

    total_reward += reward
    queue_values.append(info["avg_queue"])
    waiting_values.append(info["avg_waiting"])
    time_loss_values.append(info["avg_time_loss"])
    throughput += info["throughput"]

    done = terminated or truncated

print("\n--- REWARD TEST RESULTS ---")
print("Simulation time:", env.conn.simulation.getTime())
print("Total reward:", total_reward)
print("Average reward:", total_reward / len(queue_values))
print("Average queue:", np.mean(queue_values))
print("Average waiting:", np.mean(waiting_values))
print("Average time loss:", np.mean(time_loss_values))
print("Throughput:", throughput)

env.close()
