import simulation.network_info as netinfo
import simulation.traffic_monitor as trmonitor
import simulation.signal_controller as sc
import traci
import os
import sumolib
import numpy as np

project_root = os.path.dirname(os.path.abspath(__file__))
config_file=os.path.join(project_root, "network", "osm.sumocfg")
sumo_binary = sumolib.checkBinary("sumo-gui")
cmd=[sumo_binary, "-c", config_file, "--start"]

traci.start(cmd)
conn=traci 
sc.initialize_controller(conn)
network_summary=netinfo.get_network_summary(conn)
incoming_edges=network_summary["incoming_edges"]["M"]
lanes=[]
for edge in incoming_edges:
    if edge.startswith(":"):
        continue
    lane_count=conn.edge.getLaneNumber(edge)
    for id in range(lane_count):
        lanes.append(f"{edge}_{id}")
        
step_count=0
while conn.simulation.getMinExpectedNumber()>0:
    traci.simulationStep()
    elapsed_green=sc.update_green_timer(conn)
    step_count+=1
    if(step_count % 5 == 0):
        observations=trmonitor.get_lane_observation(conn,lanes)
        state=trmonitor.get_state_array(observations)
    current=conn.simulation.getDepartedIDList()
    for vehicle in current:
        trmonitor.initialize_trip(conn,vehicle)
    vehicles=conn.vehicle.getIDList()
    for vehicle in vehicles:
        trmonitor.update_trip_data(conn,vehicle)
    finals=conn.simulation.getArrivedIDList()
    for vehicle in finals:
            trmonitor.finalize_trip(conn,vehicle)
    if(step_count % 10 == 0):
        observations=trmonitor.get_lane_observation(conn,lanes)
        state=trmonitor.get_state_array(observations)
traci.close()
stats = trmonitor.get_trip_stats()
