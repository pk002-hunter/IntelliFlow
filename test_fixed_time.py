
import os
import libsumo as traci
import sumolib

import simulation.network_info as netinfo
import simulation.traffic_monitor as trmonitor


def main():
    project_root = os.path.dirname(os.path.abspath(__file__))
    config = os.path.join(project_root, "network", "osm.sumocfg")

    sumo_binary = sumolib.checkBinary("sumo")

    cmd = [
        sumo_binary,
        "-c", config,
        "--start",
        "--seed", "42"
    ]

    # Reset monitoring data
    trmonitor.active_trips.clear()
    trmonitor.completed_trips.clear()

    traci.start(cmd)
    conn = traci

    try:
        network = netinfo.get_network_summary(conn)
        incoming_edges = network["incoming_edges"]["M"]

        incoming_lanes = []
        for edge_id in incoming_edges:
            edge = conn.edge.getIDList()
            if edge_id.startswith(":"):
                continue

            lane_count = conn.edge.getLaneNumber(edge_id)
            for i in range(lane_count):
                incoming_lanes.append(f"{edge_id}_{i}")

        print("Incoming lanes:", incoming_lanes)

        previous_time_loss = {}

        queue_sum = 0
        waiting_sum = 0
        time_loss_sum = 0
        samples = 0
        throughput = 0

        while conn.simulation.getTime() < 3600:
            conn.simulationStep()

            departed = conn.simulation.getDepartedIDList()
            for vehicle_id in departed:
                trmonitor.initialize_trip(conn, vehicle_id)

            active = conn.vehicle.getIDList()
            for vehicle_id in active:
                trmonitor.update_trip_data(conn, vehicle_id)

            arrived = conn.simulation.getArrivedIDList()
            for vehicle_id in arrived:
                trmonitor.finalize_trip(conn, vehicle_id)

            observations = trmonitor.get_lane_observation(
                conn, incoming_lanes
            )

            current_queue = sum(
                lane["queue_count"]
                for lane in observations.values()
            )

            current_waiting = trmonitor.get_average_waiting_time(
                conn, incoming_lanes
            )

            current_time_loss = trmonitor.get_time_loss_delta(
                conn, previous_time_loss
            )

            queue_sum += current_queue
            waiting_sum += current_waiting
            time_loss_sum += current_time_loss
            samples += 1

            throughput += len(arrived)

            if samples % 300 == 0:
                print(
                    f"Time: {conn.simulation.getTime():.0f}s | "
                    f"Queue: {current_queue} | "
                    f"Phase: {conn.trafficlight.getPhase('M')}"
                )

        print("\n--- FIXED-TIME RESULTS ---")
        print("Simulation time:", conn.simulation.getTime())
        print("Average queue:", queue_sum / samples)
        print("Average waiting:", waiting_sum / samples)
        print("Average time loss:", time_loss_sum / samples)
        print("Throughput:", throughput)

        print("\nTrip statistics:")
        print(trmonitor.get_trip_stats())

    finally:
        conn.close()


if __name__ == "__main__":
    main()
