junction="M"
Green_phases=[0,2]
Yellow_phases={0:1, 2:3}
Min_green=25
Max_green=60
Yellow_duration=3
observation_interval=5

def apply_action(conn, action, elapsed_green):
    current_phase = conn.trafficlight.getPhase(junction)

    if current_phase not in Green_phases:
        return None

    if elapsed_green >= Max_green:
        conn.trafficlight.setPhase(
            junction, Yellow_phases[current_phase]
        )
        return "forced"

    elif action == 1 and elapsed_green >= Min_green:
        conn.trafficlight.setPhase(
            junction, Yellow_phases[current_phase]
        )
        return "requested"

    return None
def next_green(current_phase):
    if current_phase==0:
        return 2
    elif current_phase==2:
        return 0
    else:
        return None
def get_elapsed_green(conn):
    phase = conn.trafficlight.getPhase(junction)

    if phase not in Green_phases:
        return 0.0

    return (
        conn.trafficlight.getPhaseDuration(junction)
        - conn.trafficlight.getNextSwitch(junction)
        + conn.simulation.getTime()
    )
green_start_time = None
last_green_phase = None

def initialize_controller(conn):
    global green_start_time, last_green_phase

    conn.trafficlight.setPhase(junction, 0)
    conn.trafficlight.setPhaseDuration(junction, 100000)

    green_start_time = conn.simulation.getTime()
    last_green_phase = 0
def update_green_timer(conn):
    global green_start_time, last_green_phase

    phase = conn.trafficlight.getPhase(junction)
    current_time = conn.simulation.getTime()

    if phase in Green_phases and phase != last_green_phase:
        green_start_time = current_time
        conn.trafficlight.setPhaseDuration(junction, 100000)

    last_green_phase = phase

    if phase in Green_phases:
        return current_time - green_start_time

    return 0
