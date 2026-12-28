from gymnasium.utils.env_checker import check_env
from simulation.sumo_env import SumoEnv

env = SumoEnv()

check_env(env)

print("Environment check passed!")

env.close()