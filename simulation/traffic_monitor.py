import numpy as np
active_trips={}
completed_trips={}

def initialize_trip(conn,vehicle_id):
    trip_record={
         "id": vehicle_id,

        # Departure information
        "depart": conn.vehicle.getDeparture(vehicle_id),
        "departLane": conn.vehicle.getLaneID(vehicle_id),
        "departPos": conn.vehicle.getLanePosition(vehicle_id),
        "departSpeed": conn.vehicle.getSpeed(vehicle_id),
        "scheduled_depart": None,
        "departDelay": None,

        # Arrival information
        "arrival": None,
        "arrivalLane": None,
        "arrivalPos": None,
        "arrivalSpeed": None,

        # Trip performance
        "duration": 0,
        "route_length": 0,
        "waitingTime": 0,
        "waitingCount": 0,
        "stopTime": 0,
        "timeLoss": 0,
        "rerouteNo": 0,
        "is_waiting": False,
        "currentEdge": None,
        "currentLane": None,
        "route": [],

        # Vehicle details
        "devices": None,
        "vtype": conn.vehicle.getTypeID(vehicle_id),
        "speedFactor": conn.vehicle.getSpeedFactor(vehicle_id),
        "vaporized": False,
        "length": conn.vehicle.getLength(vehicle_id),
        "maxSpeed": conn.vehicle.getMaxSpeed(vehicle_id),
        "vehicleClass": conn.vehicle.getVehicleClass(vehicle_id)
    }
    active_trips[vehicle_id] = trip_record
    return trip_record
def collect_trip_timing(conn,vehicle_id):
    trip_record = active_trips.get(vehicle_id)
    
    if(trip_record is None):
        return
    delta_t = conn.simulation.getDeltaT()
    speed=conn.vehicle.getSpeed(vehicle_id)
    if(speed<=0.1):
        trip_record["waitingTime"]+=delta_t
        if(trip_record["is_waiting"]==False):
            trip_record["waitingCount"]+=1
        trip_record["is_waiting"] = True
    else:
        trip_record["is_waiting"] = False
    current_time=conn.simulation.getTime()
    durations=current_time-trip_record["depart"]
    trip_record["duration"]=durations
    trip_record["timeLoss"]=conn.vehicle.getTimeLoss(vehicle_id)
       
def collect_trip_route(conn,vehicle_id):
    record=active_trips.get(vehicle_id)
    if(record is None):
        return
    current_route=conn.vehicle.getRoute(vehicle_id)
    record["currentEdge"]=conn.vehicle.getRoadID(vehicle_id)
    record["currentLane"]=conn.vehicle.getLaneID(vehicle_id)
    record["route_length"]=conn.vehicle.getDistance(vehicle_id)
    record["route"]=list(current_route)

def update_trip_data(conn,vehicle_id):
    record=active_trips.get(vehicle_id)
    if(record is None):
        return
    collect_trip_timing(conn,vehicle_id)
    collect_trip_route(conn,vehicle_id)

def finalize_trip(conn,vehicle_id):
    record=active_trips.get(vehicle_id)
    if(record is None):
        return
    record=active_trips.pop(vehicle_id)
    completed_trips[vehicle_id]=record

def get_trip_data(vehicle_id):
    record=active_trips.get(vehicle_id)
    if(record is None):
        record=completed_trips.get(vehicle_id)
    if(record is None):
        return None
        
    return record

def get_trip_stats():
    if(not completed_trips):
        return None
    total_duration=0
    total_waiting_time=0
    total_time_loss=0
    total_vehicles=len(completed_trips)
    for vehicle in completed_trips.values():
        total_duration+=vehicle['duration']
        total_waiting_time+=vehicle['waitingTime']
        total_time_loss+=vehicle['timeLoss']
    average_duration=total_duration/total_vehicles
    average_waiting_time=total_waiting_time/total_vehicles
    average_time_loss=total_time_loss/total_vehicles
    return {
    "total_vehicles": total_vehicles,
    "average_duration": average_duration,
    "average_waiting_time": average_waiting_time,
    "average_time_loss": average_time_loss
}
    
def get_lane_observation(conn, incoming_lanes, camera_range=None):
    observation = {}
    for lane_id in incoming_lanes:
        observation[lane_id] = {}
        total_waiting_time = 0.0
        total_speed = 0.0
        vehicle_ids = conn.lane.getLastStepVehicleIDs(lane_id)

        if camera_range is not None:
            lane_length = conn.lane.getLength(lane_id)
            min_pos = max(0.0, lane_length - camera_range)
            vehicle_ids = [
                vid for vid in vehicle_ids
                if conn.vehicle.getLanePosition(vid) >= min_pos
            ]
            vehicle_count = len(vehicle_ids)
            queue_count = 0
            for vid in vehicle_ids:
                speed = conn.vehicle.getSpeed(vid)
                total_waiting_time += conn.vehicle.getAccumulatedWaitingTime(vid)
                total_speed += speed
                if speed <= 0.1:
                    queue_count += 1
        else:
            for vid in vehicle_ids:
                total_waiting_time += conn.vehicle.getWaitingTime(vid)
                total_speed += conn.vehicle.getSpeed(vid)
            vehicle_count = conn.lane.getLastStepVehicleNumber(lane_id)
            queue_count = conn.lane.getLastStepHaltingNumber(lane_id)

        if vehicle_count > 0:
            average_waiting_time = total_waiting_time / vehicle_count
            average_vehicle_speed = total_speed / vehicle_count
        else:
            average_waiting_time = 0.0
            average_vehicle_speed = 0.0

        observation[lane_id]["vehicle_count"] = vehicle_count
        observation[lane_id]["queue_count"] = queue_count
        observation[lane_id]["average_waiting_time"] = average_waiting_time
        observation[lane_id]["average_vehicle_speed"] = average_vehicle_speed

    return observation
def get_state_array(observation):
    state=[]
    for lane in observation:
        state.append(observation[lane]["vehicle_count"])
        state.append(observation[lane]["queue_count"])
        state.append(observation[lane]["average_waiting_time"])
        state.append(observation[lane]["average_vehicle_speed"])
    return np.array(state, dtype=np.float32)

def get_total_waiting_time(conn, incoming_lanes):
    total_waiting_time=0.0
    for lane in incoming_lanes:
        vehicles = conn.lane.getLastStepVehicleIDs(lane)
        for vehicle_id in vehicles:
            total_waiting_time+=conn.vehicle.getWaitingTime(vehicle_id)
    return total_waiting_time

def get_average_waiting_time(conn, incoming_lanes):
    total_waiting = 0
    vehicle_count = 0

    for lane_id in incoming_lanes:
        vehicles = conn.lane.getLastStepVehicleIDs(lane_id)

        for vehicle_id in vehicles:
            total_waiting += conn.vehicle.getWaitingTime(vehicle_id)
            vehicle_count += 1

    return total_waiting / vehicle_count if vehicle_count > 0 else 0
def get_time_loss_delta(conn, previous_time_loss):
    total_delta = 0.0

    active_vehicles = conn.vehicle.getIDList()

    for vehicle_id in active_vehicles:
        current_loss = conn.vehicle.getTimeLoss(vehicle_id)

        previous_loss = previous_time_loss.get(vehicle_id, 0.0)

        total_delta += max(0, current_loss - previous_loss)

        previous_time_loss[vehicle_id] = current_loss

    return total_delta