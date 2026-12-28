from stable_baselines3 import PPO
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.env_checker import check_env
from stable_baselines3.common.vec_env import DummyVecEnv, VecNormalize
from simulation.sumo_env import SumoEnv


# Create environment
env = DummyVecEnv([lambda: Monitor(SumoEnv())])

env = VecNormalize(
    env,
    norm_obs=True,
    norm_reward=True,
    clip_obs=10.0
)


# Create PPO model
model = PPO(
    "MlpPolicy",
    env,
    learning_rate=3e-4,
    n_steps=2048,
    batch_size=128,
    n_epochs=10,
    ent_coef=0.01,
    gamma=0.99,
    gae_lambda=0.95,
    clip_range=0.2,
    verbose=1,
    tensorboard_log="./ppo_tensorboard/"
)

# Train
model.learn(total_timesteps=200000, tb_log_name="ppo_traffic_v5")

# Save model
model.save("ppo_traffic_v5")
env.save("vecnormalize_v5.pkl")
env.close()
