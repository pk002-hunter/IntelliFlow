
import gymnasium as gym
from gymnasium import spaces
import numpy as np
import libsumo as traci
import os
import sumolib

import simulation.network_info as netinfo
import simulation.traffic_monitor as trmonitor
import simulation.signal_controller as sc


class SumoEnv(gym.Env):

    def __init__(self, adaptive=True):
        super().__init__()

        self.adaptive = adaptive

        self.action_space = spaces.Discrete(2)

        self.observation_space = spaces.Box(
            low=0,
            high=np.inf,
            shape=(43,),
            dtype=np.float32
        )

        self.conn = None
        self.lanes = []
        self.incoming_edges = []
        self.step_count = 0
        self.previous_time_loss = {}

        self.starvation_threshold = 120.0
        self.camera_range = 80.0

    def reset(self, seed=None, options=None):
        super().reset(seed=seed)

        project_root = os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )

        config_file = os.path.join(
            project_root, "network", "osm_ext.sumocfg"
        )

        sumo_binary = sumolib.checkBinary("sumo")
        run_seed = seed if seed is not None else int(self.np_random.integers(0, 100000))
        cmd = [
            sumo_binary,
            "-c", config_file,
            "--start",
            "--time-to-teleport", "300",
            "--seed", str(run_seed)
        ]

        if self.conn is not None:
            self.conn.close()

        trmonitor.active_trips.clear()
        trmonitor.completed_trips.clear()

        traci.start(cmd)
        self.conn = traci

        if self.adaptive:
            sc.initialize_controller(self.conn)

        network_summary = netinfo.get_network_summary(self.conn)
        incoming_edges = network_summary["incoming_edges"]["M"]

        self.lanes = []
        self.incoming_edges = sorted(
            edge for edge in incoming_edges if not edge.startswith(":")
        )
        self.previous_time_loss = {}

        for edge in self.incoming_edges:
            lane_count = self.conn.edge.getLaneNumber(edge)

            for i in range(lane_count):
                self.lanes.append(f"{edge}_{i}")

        self.step_count = 0

        cam_observations = trmonitor.get_lane_observation(
            self.conn, self.lanes, camera_range=self.camera_range
        )

        state = trmonitor.get_state_array(cam_observations)

        phase = self.conn.trafficlight.getPhase("M")

        phase_state = np.array(
            [1, 0] if phase in [0, 1] else [0, 1],
            dtype=np.float32
        )

        elapsed_green_state = np.array(
            [0.0], dtype=np.float32
        )

        state = np.concatenate((
            state,
            phase_state,
            elapsed_green_state
        )).astype(np.float32)

        return state, {}

    def get_co2_emissions(self):
        """Total CO2 emissions (mg/s) across all incoming edges."""
        return float(sum(
            self.conn.edge.getCO2Emission(edge_id)
            for edge_id in self.incoming_edges
        ))

    def get_ambulance_stopped(self):
        """Count stopped emergency vehicles (speed <= 0.1 m/s) on incoming lanes."""
        stopped = 0.0
        for lane_id in self.lanes:
            for vehicle_id in self.conn.lane.getLastStepVehicleIDs(lane_id):
                if (
                    self.conn.vehicle.getVehicleClass(vehicle_id) == "emergency"
                    and self.conn.vehicle.getSpeed(vehicle_id) <= 0.1
                ):
                    stopped += 1.0
        return stopped

    def get_max_edge_queue(self, observations):
        """Maximum halted-vehicle queue across the 4 incoming edges (fairness metric)."""
        edge_queues = {edge: 0.0 for edge in self.incoming_edges}
        for lane_id, obs in observations.items():
            edge_id = lane_id.rsplit("_", 1)[0]
            if edge_id in edge_queues:
                edge_queues[edge_id] += obs["queue_count"]
        return max(edge_queues.values()) if edge_queues else 0.0

    def get_pending_by_edge(self):
        """Count vehicles waiting outside the network to spawn on each incoming edge."""
        counts = {edge: 0.0 for edge in self.incoming_edges}
        pending_ids = self.conn.simulation.getPendingVehicles()

        for vehicle_id in pending_ids:
            route = self.conn.vehicle.getRoute(vehicle_id)
            if route and route[0] in counts:
                counts[route[0]] += 1.0

        pending_array = np.array(
            [counts[edge] for edge in self.incoming_edges],
            dtype=np.float32
        )
        return pending_array, len(pending_ids)

    def get_speed_score(self):
        """
        Average individual vehicle speed / maximum speed.
        Calculated over vehicles on incoming lanes.
        """

        speed_ratios = []

        for lane_id in self.lanes:
            vehicle_ids = self.conn.lane.getLastStepVehicleIDs(
                lane_id
            )

            for vehicle_id in vehicle_ids:
                speed = self.conn.vehicle.getSpeed(vehicle_id)
                max_speed = self.conn.vehicle.getMaxSpeed(vehicle_id)

                if max_speed > 0:
                    speed_ratios.append(
                        np.clip(speed / max_speed, 0.0, 1.0)
                    )

        return float(np.mean(speed_ratios)) if speed_ratios else 0.0

    def get_starvation_count(self):
        """
        Count vehicles whose current waiting time exceeds
        the starvation threshold.
        """

        starvation_count = 0

        for lane_id in self.lanes:
            vehicle_ids = self.conn.lane.getLastStepVehicleIDs(
                lane_id
            )

            for vehicle_id in vehicle_ids:
                waiting_time = self.conn.vehicle.getWaitingTime(
                    vehicle_id
                )

                if waiting_time > self.starvation_threshold:
                    starvation_count += 1

        return starvation_count

    def step(self, action):

        queue_sum = 0
        max_edge_queue_sum = 0.0
        queue_samples = 0
        waiting_sum = 0
        time_loss_sum = 0
        pending_sum = 0.0
        co2_sum = 0.0
        amb_stopped_sum = 0.0

        speed_score_sum = 0
        starvation_sum = 0
        requested_switches = 0
        forced_switches = 0

        completed_before = len(trmonitor.completed_trips)

        elapsed_green = 0.0
        phase0_switches = 0
        phase2_switches = 0

        phase0_green_duration = 0.0
        phase2_green_duration = 0.0
         # Track actual green-to-yellow transitions.
        if self.adaptive:
            current_phase = self.conn.trafficlight.getPhase("M")
            elapsed_green = sc.update_green_timer(self.conn)
            if current_phase in [0, 2]:
                switch_reason = sc.apply_action(
                self.conn, action, elapsed_green
                )
        
                if switch_reason == "requested":
                    requested_switches += 1
        
                    if current_phase == 0:
                        phase0_switches += 1
                        phase0_green_duration += elapsed_green
                    else:
                        phase2_switches += 1
                        phase2_green_duration += elapsed_green
            
                elif switch_reason == "forced":
                    forced_switches += 1
        for _ in range(5):

            self.conn.simulationStep()

            if self.adaptive:
                elapsed_green = sc.update_green_timer(self.conn)
            else:
                elapsed_green = sc.get_elapsed_green(self.conn)

            departed = self.conn.simulation.getDepartedIDList()

            for vehicle_id in departed:
                trmonitor.initialize_trip(
                    self.conn, vehicle_id
                )

            active_vehicles = self.conn.vehicle.getIDList()

            for vehicle_id in active_vehicles:
                trmonitor.update_trip_data(
                    self.conn, vehicle_id
                )

            arrived = self.conn.simulation.getArrivedIDList()

            for vehicle_id in arrived:
                trmonitor.finalize_trip(
                    self.conn, vehicle_id
                )

           

            observations = trmonitor.get_lane_observation(
                self.conn, self.lanes
            )

            current_waiting = trmonitor.get_average_waiting_time(
                self.conn, self.lanes
            )

            current_queue = sum(
                lane["queue_count"]
                for lane in observations.values()
            )
            current_max_edge_queue = self.get_max_edge_queue(observations)
            pending_count = len(self.conn.simulation.getPendingVehicles())
            current_time_loss = trmonitor.get_time_loss_delta(
                self.conn, self.previous_time_loss
            ) + pending_count

            current_co2 = self.get_co2_emissions()
            current_amb_stopped = self.get_ambulance_stopped()
            current_speed_score = self.get_speed_score()
            current_starvation = self.get_starvation_count()

            queue_sum += current_queue
            max_edge_queue_sum += current_max_edge_queue
            waiting_sum += current_waiting
            time_loss_sum += current_time_loss
            pending_sum += pending_count
            co2_sum += current_co2
            amb_stopped_sum += current_amb_stopped

            speed_score_sum += current_speed_score
            starvation_sum += current_starvation

            queue_samples += 1

            if self.conn.simulation.getMinExpectedNumber() <= 0:
                break

        throughput = (
            len(trmonitor.completed_trips) - completed_before
        )

        avg_queue = (
            queue_sum / queue_samples if queue_samples else 0
        )

        avg_max_edge_queue = (
            max_edge_queue_sum / queue_samples if queue_samples else 0
        )

        avg_waiting = (
            waiting_sum / queue_samples if queue_samples else 0
        )

        avg_time_loss = (
            time_loss_sum / queue_samples if queue_samples else 0
        )

        avg_pending = (
            pending_sum / queue_samples if queue_samples else 0
        )

        avg_co2 = (
            co2_sum / queue_samples if queue_samples else 0
        )

        avg_amb_stopped = (
            amb_stopped_sum / queue_samples if queue_samples else 0
        )

        avg_speed_score = (
            speed_score_sum / queue_samples if queue_samples else 0
        )

        avg_starvation = (
            starvation_sum / queue_samples if queue_samples else 0
        )

        # Agent observation uses ONLY the 80m camera zone nearest the stop line
        cam_observations = trmonitor.get_lane_observation(
            self.conn, self.lanes, camera_range=self.camera_range
        )
        state = trmonitor.get_state_array(cam_observations)

        phase = self.conn.trafficlight.getPhase("M")

        phase_state = np.array(
            [1, 0] if phase in [0, 1] else [0, 1],
            dtype=np.float32
        )

        elapsed_green_state = np.array(
            [elapsed_green], dtype=np.float32
        )

        state = np.concatenate((
            state,
            phase_state,
            elapsed_green_state
        )).astype(np.float32)

        # 5-seed Fixed-Time baselines on 200m ACTUAL_ext.net.xml (teleport=300):
        # queue=84.666, max_edge_queue=35.139, time_loss+pending=191.181, co2_per_s=238809.7
        queue_score = avg_queue / 84.666
        time_loss_score = avg_time_loss / 191.181
        fairness_score = avg_max_edge_queue / 35.139
        co2_score = avg_co2 / 238809.7

        queue_reward = -0.25 * queue_score
        waiting_reward = 0.0
        time_loss_reward = -0.40 * time_loss_score
        fairness_reward = -0.20 * fairness_score
        co2_reward = -0.15 * co2_score
        ambulance_reward = -0.50 * avg_amb_stopped
        switch_penalty = -0.15 * (requested_switches + forced_switches)
        reward = (
            queue_reward
            + waiting_reward
            + time_loss_reward
            + fairness_reward
            + co2_reward
            + ambulance_reward
            + switch_penalty
        )

        self.step_count += 1

        terminated = (
            self.conn.simulation.getMinExpectedNumber() <= 0
        )

        truncated = self.step_count * 5 >= 3600

        info = {
            "total_queue": current_queue,
            "avg_queue": avg_queue,
            "avg_max_edge_queue": avg_max_edge_queue,
            "avg_waiting": avg_waiting,
            "avg_time_loss": avg_time_loss,
            "avg_pending": avg_pending,
            "pending_end": pending_count,
            "avg_co2": avg_co2,
            "amb_stopped_s": amb_stopped_sum,
            "throughput": throughput,
            "signal_phase": phase,

            "queue_reward": queue_reward,
            "waiting_reward": waiting_reward,
            "time_loss_reward": time_loss_reward,
            "fairness_reward": fairness_reward,
            "co2_reward": co2_reward,
            "ambulance_reward": ambulance_reward,
            "reward": reward,
            "switch_penalty": switch_penalty,

            # New diagnostic measurements
            "speed_score": avg_speed_score,
            "starvation_count": avg_starvation,
            "requested_switches": requested_switches,
            "forced_switches": forced_switches,
            "total_switches": requested_switches + forced_switches,
            "phase0_switches": phase0_switches,
            "phase2_switches": phase2_switches,
            "phase0_green_duration": phase0_green_duration,
            "phase2_green_duration": phase2_green_duration
        }

        return state, reward, terminated, truncated, info

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None
