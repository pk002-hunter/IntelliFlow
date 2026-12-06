"""
Multi-Agent Reinforcement Learning (MARL) Corridor Environment for Haldwani Spine.
Coordinates Kusumkhera <-> Mukhani <-> Tikonia simultaneously using shared MAPPO observations
to create dynamic green waves across Kaladhungi Road and clear downstream spillback.
"""
import os
import sys
import uuid
import numpy as np
import gymnasium as gym
from gymnasium import spaces
from typing import Optional, Dict, Any, Tuple, List

try:
    from ..utils.sumo_utils import setup_sumo_path, get_sumo_binary
except (ImportError, ValueError):
    try:
        from src.utils.sumo_utils import setup_sumo_path, get_sumo_binary
    except ImportError:
        from utils.sumo_utils import setup_sumo_path, get_sumo_binary

setup_sumo_path()

try:
    import traci
except ImportError:
    traci = None


# Spine Agents along Kaladhungi Road: West Gateway -> Central 10L Junction -> East Hub
SPINE_JUNCTIONS: List[Dict[str, Any]] = [
    {
        "tls_id": "Kusumkhera",
        "incoming_lanes": [
            "Uncha2Kusum_0", "Uncha2Kusum_1", "Uncha2Kusum_2",
            "Gas2Kusum_0", "Gas2Kusum_1",
            "KW2Kusum_0", "KW2Kusum_1", "KW2Kusum_2",
        ],
        "incoming_edges": ["Uncha2Kusum", "Gas2Kusum", "KW2Kusum"],
        "ew_edges": ["Uncha2Kusum", "KW2Kusum"],
        "ns_green": 2,
        "ns_yellow": 3,
        "ew_green": 0,
        "ew_yellow": 1,
    },
    {
        "tls_id": "Mukhani",
        "incoming_lanes": [
            "Canal2Mukhani_0", "Canal2Mukhani_1",
            "Heera2Mukhani_0", "Heera2Mukhani_1", "Heera2Mukhani_2",
            "Chhoti2Mukhani_0", "Chhoti2Mukhani_1",
            "Uncha2Mukhani_0", "Uncha2Mukhani_1", "Uncha2Mukhani_2",
        ],
        "incoming_edges": ["Canal2Mukhani", "Heera2Mukhani", "Chhoti2Mukhani", "Uncha2Mukhani"],
        "ew_edges": ["Heera2Mukhani", "Uncha2Mukhani"],
        "ns_green": 2,
        "ns_yellow": 3,
        "ew_green": 0,
        "ew_yellow": 1,
    },
    {
        "tls_id": "Tikonia",
        "incoming_lanes": [
            "Judge2Tikonia_0", "Judge2Tikonia_1", "Judge2Tikonia_2",
            "BaseHosp2Tikonia_0", "BaseHosp2Tikonia_1",
            "Patel2Tikonia_0", "Patel2Tikonia_1", "Patel2Tikonia_2",
            "Heera2Tikonia_0", "Heera2Tikonia_1", "Heera2Tikonia_2",
        ],
        "incoming_edges": ["Judge2Tikonia", "BaseHosp2Tikonia", "Patel2Tikonia", "Heera2Tikonia"],
        "ew_edges": ["BaseHosp2Tikonia", "Heera2Tikonia"],
        "ns_green": 0,
        "ns_yellow": 1,
        "ew_green": 2,
        "ew_yellow": 3,
    },
]

# Inter-junction arterial segments carrying progressing platoons between agents
EASTBOUND_PLATOON_EDGES = ["KW2Kusum", "Kusum2Uncha", "Uncha2Mukhani", "Mukhani2Heera", "Heera2Tikonia"]
WESTBOUND_PLATOON_EDGES = ["Tikonia2Heera", "Heera2Mukhani", "Mukhani2Uncha", "Uncha2Kusum", "Kusum2KW"]


class HaldwaniSpineMAPPOEnv(gym.Env):
    """
    Multi-Agent Coordinated Corridor Environment for the Haldwani arterial spine:
    Kusumkhera <-> Mukhani <-> Tikonia.

    Action Space:
        MultiDiscrete([2, 2, 2]):
            Action index k sets target axis for junction k (0=NS/Collector Green, 1=EW Kaladhungi Arterial Green).

    Observation Space:
        Box(128,) float32 in [0.0, 1.0]:
            - 29 incoming lanes across 3 junctions x 4 metrics (halting, speed, wait, density) = 116 dims
            - 3 junctions x 3 signal phase features ([is_ns_green, is_ew_green, dwell_time]) = 9 dims
            - 3 shared green-wave corridor platoon & emergency indicators = 3 dims
    """

    metadata = {"render_modes": ["human", "rgb_array"], "render_fps": 10}

    def __init__(
        self,
        cfg_file: str = "sumo/networks/haldwani_full/haldwani.sumocfg",
        delta_time: int = 5,
        yellow_duration: int = 3,
        min_green: int = 5,
        max_steps: int = 3600,
        gui: bool = False,
        gui_delay: int = 50,
        tripinfo_output: Optional[str] = None,
        lane_capacity: float = 25.0,
        max_speed: float = 13.89,
        starvation_threshold: float = 120.0,
    ):
        super().__init__()
        if traci is None:
            raise ImportError("SUMO 'traci' module is required. Ensure SUMO is installed and SUMO_HOME is set.")

        project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
        resolved_cfg = os.path.abspath(cfg_file)
        if not os.path.exists(resolved_cfg):
            cand = os.path.join(project_root, cfg_file)
            if os.path.exists(cand):
                resolved_cfg = cand
        self.cfg_file = resolved_cfg

        self.junctions = SPINE_JUNCTIONS
        self.num_agents = len(self.junctions)
        self.total_lanes = sum(len(j["incoming_lanes"]) for j in self.junctions)

        self.delta_time = int(delta_time)
        self.yellow_duration = int(yellow_duration)
        self.min_green = int(min_green)
        self.max_steps = int(max_steps)
        self.gui = gui
        self.gui_delay = int(gui_delay)
        self.tripinfo_output = tripinfo_output
        self.lane_capacity = float(lane_capacity)
        self.max_speed = float(max_speed)
        self.starvation_threshold = float(starvation_threshold)

        # Multi-agent simultaneous discrete actions: [a_Kusumkhera, a_Mukhani, a_Tikonia]
        self.action_space = spaces.MultiDiscrete([2] * self.num_agents)

        # Shared centralized observation vector: 29*4 + 3*3 + 3 = 128 dims
        obs_dim = self.total_lanes * 4 + self.num_agents * 3 + 3
        self.observation_space = spaces.Box(low=0.0, high=1.0, shape=(obs_dim,), dtype=np.float32)

        self.conn = None
        self.conn_label = None
        self.is_closed = True
        self.sim_step = 0
        self.current_axes = [1, 1, 1]  # Start EW Arterial green along spine (action=1)
        self.time_in_phase = [0, 0, 0]
        self.prev_halting = 0.0

        self.episode_rewards: List[float] = []
        self.episode_halting: List[float] = []
        self.episode_speeds: List[float] = []
        self.episode_co2: List[float] = []
        self.episode_wave_alignments: List[float] = []

    def _get_sumo_cmd(self, seed: Optional[int] = None) -> List[str]:
        binary = get_sumo_binary(self.gui)
        cmd = [binary, "-c", self.cfg_file, "--no-step-log", "true", "--no-warnings", "true", "--quit-on-end"]
        if self.gui:
            cmd.extend(["--start", "--delay", str(self.gui_delay)])
        if seed is not None:
            cmd.extend(["--seed", str(seed)])
        if self.tripinfo_output:
            os.makedirs(os.path.dirname(os.path.abspath(self.tripinfo_output)), exist_ok=True)
            cmd.extend(["--tripinfo-output", self.tripinfo_output])
        return cmd

    def _apply_axis_phase(self, agent_idx: int, axis: int):
        """Sets target green SUMO phase for junction agent_idx (0=NS Green, 1=EW Green)."""
        spec = self.junctions[agent_idx]
        phase = spec["ns_green"] if axis == 0 else spec["ew_green"]
        self.conn.trafficlight.setPhase(spec["tls_id"], phase)

    def _apply_yellow_phase(self, agent_idx: int):
        """Sets transition yellow SUMO phase corresponding to current active axis."""
        spec = self.junctions[agent_idx]
        yellow_phase = spec["ns_yellow"] if self.current_axes[agent_idx] == 0 else spec["ew_yellow"]
        self.conn.trafficlight.setPhase(spec["tls_id"], yellow_phase)

    def reset(self, seed: Optional[int] = None, options: Optional[Dict[str, Any]] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Resets Haldwani multi-intersection SUMO simulation."""
        super().reset(seed=seed)
        self.close()

        self.conn_label = f"marl_corridor_{uuid.uuid4().hex[:8]}"
        traci.start(self._get_sumo_cmd(seed=seed), label=self.conn_label)
        self.conn = traci.getConnection(self.conn_label)
        self.is_closed = False

        self.sim_step = 0
        self.current_axes = [1, 1, 1]  # Start aligned on East-West Kaladhungi arterial
        self.time_in_phase = [0, 0, 0]
        self.prev_halting = 0.0
        for idx in range(self.num_agents):
            self._apply_axis_phase(idx, self.current_axes[idx])

        self.episode_rewards = []
        self.episode_halting = []
        self.episode_speeds = []
        self.episode_co2 = []
        self.episode_wave_alignments = []

        return self._get_observation(), self._get_info()

    def step(self, action) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        """Executes simultaneous coordinated signal decisions across all 3 spine junctions."""
        if self.is_closed or self.conn is None:
            raise RuntimeError("Environment is closed. Call reset() before stepping.")

        actions = [int(a) % 2 for a in np.asarray(action).reshape(-1)]
        if len(actions) != self.num_agents:
            raise ValueError(f"Expected {self.num_agents} actions, got {len(actions)}")

        switching_agents = [
            idx for idx in range(self.num_agents)
            if actions[idx] != self.current_axes[idx] and self.time_in_phase[idx] >= self.min_green
        ]

        if switching_agents:
            for idx in switching_agents:
                self._apply_yellow_phase(idx)

            for _ in range(self.yellow_duration):
                self.conn.simulationStep()
                self.sim_step += 1
                for idx in range(self.num_agents):
                    if idx not in switching_agents:
                        self.time_in_phase[idx] += 1

            for idx in switching_agents:
                self.current_axes[idx] = actions[idx]
                self.time_in_phase[idx] = 0
                self._apply_axis_phase(idx, actions[idx])

            green_rem = max(1, self.delta_time - self.yellow_duration)
            for _ in range(green_rem):
                self.conn.simulationStep()
                self.sim_step += 1
                for idx in range(self.num_agents):
                    self.time_in_phase[idx] += 1
        else:
            for _ in range(self.delta_time):
                self.conn.simulationStep()
                self.sim_step += 1
                for idx in range(self.num_agents):
                    self.time_in_phase[idx] += 1

        obs = self._get_observation()
        reward, metrics = self._compute_corridor_reward(num_switched=len(switching_agents))
        terminated = bool(self.sim_step >= self.max_steps or self.conn.simulation.getMinExpectedNumber() <= 0)
        truncated = False

        self.episode_rewards.append(reward)
        self.episode_halting.append(metrics["total_halting"])
        self.episode_speeds.append(metrics["mean_speed"])
        self.episode_co2.append(metrics["co2_emissions"])
        self.episode_wave_alignments.append(metrics["green_wave_alignment"])

        info = self._get_info()
        info.update(metrics)
        info["switched_agents"] = len(switching_agents)

        if terminated:
            info["episode_summary"] = {
                "total_reward": float(np.sum(self.episode_rewards)),
                "mean_reward": float(np.mean(self.episode_rewards)),
                "mean_halting": float(np.mean(self.episode_halting)),
                "mean_speed": float(np.mean(self.episode_speeds)),
                "total_co2_kg": float(np.sum(self.episode_co2) / 1e6),
                "green_wave_alignment_rate": float(np.mean(self.episode_wave_alignments)),
            }

        return obs, reward, terminated, truncated, info

    def _get_observation(self) -> np.ndarray:
        """Builds shared 128D global observation vector for MAPPO policy."""
        features: List[float] = []

        for spec in self.junctions:
            for lane_id in spec["incoming_lanes"]:
                try:
                    halting = self.conn.lane.getLastStepHaltingNumber(lane_id)
                    speed = self.conn.lane.getLastStepMeanSpeed(lane_id)
                    wait = self.conn.lane.getWaitingTime(lane_id)
                    density = self.conn.lane.getLastStepVehicleNumber(lane_id)
                except Exception:
                    halting, speed, wait, density = 0.0, 0.0, 0.0, 0.0

                features.extend([
                    float(np.clip(halting / self.lane_capacity, 0.0, 1.0)),
                    float(np.clip(speed / self.max_speed, 0.0, 1.0)),
                    float(np.clip(wait / 300.0, 0.0, 1.0)),
                    float(np.clip(density / self.lane_capacity, 0.0, 1.0)),
                ])

        # Local phase states across the 3 agents (9 dims)
        for idx in range(self.num_agents):
            is_ns = 1.0 if self.current_axes[idx] == 0 else 0.0
            is_ew = 1.0 if self.current_axes[idx] == 1 else 0.0
            dwell = float(np.clip(self.time_in_phase[idx] / 100.0, 0.0, 1.0))
            features.extend([is_ns, is_ew, dwell])

        # Inter-agent corridor platoon & emergency ambulance state (3 dims)
        ew_platoon = sum(self._safe_edge_vehs(e) for e in EASTBOUND_PLATOON_EDGES) / 60.0
        wb_platoon = sum(self._safe_edge_vehs(e) for e in WESTBOUND_PLATOON_EDGES) / 60.0
        amb_active = 1.0 if self._has_active_ambulance() else 0.0
        features.extend([
            float(np.clip(ew_platoon, 0.0, 1.0)),
            float(np.clip(wb_platoon, 0.0, 1.0)),
            amb_active,
        ])

        return np.array(features, dtype=np.float32)

    def _safe_edge_vehs(self, edge_id: str) -> float:
        try:
            return float(self.conn.edge.getLastStepVehicleNumber(edge_id))
        except Exception:
            return 0.0

    def _has_active_ambulance(self) -> bool:
        try:
            for vid in self.conn.vehicle.getIDList():
                if self.conn.vehicle.getVehicleClass(vid) == "emergency":
                    return True
        except Exception:
            pass
        return False

    def _compute_corridor_reward(self, num_switched: int) -> Tuple[float, Dict[str, float]]:
        """
        Multi-Agent Coordinated Reward:
        Balances cumulative 3-junction queue clearing, starvation prevention,
        emergency preemption, corridor speed, and adjacent EW green-wave progression.
        """
        total_halting = 0.0
        total_waiting = 0.0
        starvation_count = 0.0
        co2_emissions = 0.0
        ambulance_delay = 0.0
        ew_queue = 0.0
        edge_speeds: List[float] = []
        per_junction_halting: Dict[str, float] = {}

        for spec in self.junctions:
            j_halt = 0.0
            for lane_id in spec["incoming_lanes"]:
                try:
                    h = self.conn.lane.getLastStepHaltingNumber(lane_id)
                    j_halt += h
                    total_halting += h
                    total_waiting += self.conn.lane.getWaitingTime(lane_id)
                    for vid in self.conn.lane.getLastStepVehicleIDs(lane_id):
                        wt = self.conn.vehicle.getWaitingTime(vid)
                        if wt > self.starvation_threshold:
                            starvation_count += 1.0
                        if self.conn.vehicle.getVehicleClass(vid) == "emergency" and wt > 0:
                            ambulance_delay += wt
                except Exception:
                    pass
            per_junction_halting[spec["tls_id"]] = float(j_halt)

            for edge_id in spec["incoming_edges"]:
                try:
                    co2_emissions += self.conn.edge.getCO2Emission(edge_id)
                    edge_speeds.append(self.conn.edge.getLastStepMeanSpeed(edge_id))
                    if edge_id in spec["ew_edges"]:
                        ew_queue += self.conn.edge.getLastStepHaltingNumber(edge_id)
                except Exception:
                    pass

        mean_speed = float(np.mean(edge_speeds)) if edge_speeds else 0.0

        # Green-Wave alignment score across adjacent spine pairs:
        # Pair 1: Kusumkhera <-> Mukhani, Pair 2: Mukhani <-> Tikonia
        aligned_pairs = 0
        if self.current_axes[0] == 1 and self.current_axes[1] == 1:
            aligned_pairs += 1
        if self.current_axes[1] == 1 and self.current_axes[2] == 1:
            aligned_pairs += 1
        green_wave_alignment = aligned_pairs / 2.0

        # Reward alignment only when East-West arterial actually carries platoon demand
        platoon_load = sum(self._safe_edge_vehs(e) for e in EASTBOUND_PLATOON_EDGES + WESTBOUND_PLATOON_EDGES)
        wave_bonus = 2.0 * green_wave_alignment if (platoon_load > 10 or ew_queue > 4) else 0.0

        # Axis-imbalance quadratic starvation penalty across each junction
        blocked_pressure = 0.0
        for idx, spec in enumerate(self.junctions):
            active_ew = self.current_axes[idx] == 1
            for edge_id in spec["incoming_edges"]:
                is_ew_edge = edge_id in spec["ew_edges"]
                if active_ew != is_ew_edge:
                    try:
                        q_blocked = float(self.conn.edge.getLastStepHaltingNumber(edge_id))
                        blocked_pressure += (q_blocked ** 1.25)
                    except Exception:
                        pass

        queue_delta = self.prev_halting - total_halting
        self.prev_halting = float(total_halting)

        # Scaled dense reward (~[-5, +3] per step) for rapid stable critic convergence
        reward = (
            -(0.12 * total_halting)
            - (0.04 * blocked_pressure)
            + (0.20 * queue_delta)
            - (0.005 * (total_waiting / 10.0))
            - (0.02 * starvation_count)
            - (1.5 * ambulance_delay)
            + (0.8 * (mean_speed / self.max_speed))
            + (0.4 * wave_bonus)
            - (0.25 * float(num_switched))
        )

        metrics = {
            "total_halting": float(total_halting),
            "total_waiting_time": float(total_waiting),
            "mean_speed": float(mean_speed),
            "co2_emissions": float(co2_emissions),
            "starvation_count": float(starvation_count),
            "green_wave_alignment": float(green_wave_alignment),
            "kusumkhera_halting": per_junction_halting["Kusumkhera"],
            "mukhani_halting": per_junction_halting["Mukhani"],
            "tikonia_halting": per_junction_halting["Tikonia"],
        }
        return float(reward), metrics

    def _get_info(self) -> Dict[str, Any]:
        return {
            "sim_step": self.sim_step,
            "current_axes": list(self.current_axes),
            "time_in_phase": list(self.time_in_phase),
        }

    def close(self):
        if not self.is_closed and self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            finally:
                self.conn = None
                self.is_closed = True


def make_marl_env(**kwargs) -> HaldwaniSpineMAPPOEnv:
    """Factory helper instantiating the 3-junction coordinated Haldwani Spine MAPPO env."""
    return HaldwaniSpineMAPPOEnv(**kwargs)
