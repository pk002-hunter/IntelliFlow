def get_junctioninfo(conn):
    junctions = conn.junction.getIDList()
    jcords={}
    for junction in junctions:
        jcords[junction] = conn.junction.getPosition(junction)
    
    return jcords

def get_edgeinfo(conn):
    edges = conn.edge.getIDList()
    einfo = {}
    for edge in edges:
        einfo[edge] = {}
        einfo[edge]['lane_number'] = conn.edge.getLaneNumber(edge)
    return einfo

def get_laneinfo(conn):
    lanes = conn.lane.getIDList()
    linfo = {}
    for lane in lanes:
        linfo[lane] = {}
        linfo[lane]['edge'] = conn.lane.getEdgeID(lane)
        linfo[lane]['length'] = conn.lane.getLength(lane)
        linfo[lane]['max_speed'] = conn.lane.getMaxSpeed(lane)
        linfo[lane]['width'] = conn.lane.getWidth(lane)
    return linfo

def get_incoming_outgoing_edges(conn,junction_id):
    incoming_edges = conn.junction.getIncomingEdges(junction_id)
    outgoing_edges = conn.junction.getOutgoingEdges(junction_id)
    return incoming_edges, outgoing_edges

def get_traffic_light_info(conn):
    traffic_lights = conn.trafficlight.getIDList()
    tl_info = {}
    for tl in traffic_lights:
        tl_info[tl] = {}
        tl_info[tl]['controlled_lanes'] = conn.trafficlight.getControlledLanes(tl)
        tl_info[tl]['controlled_links'] = conn.trafficlight.getControlledLinks(tl)
        tl_info[tl]['program'] = conn.trafficlight.getProgram(tl)
        tl_info[tl]['state'] = conn.trafficlight.getRedYellowGreenState(tl)
    return tl_info

def get_network_summary(conn):
    summary = {}
    summary['junctions'] = get_junctioninfo(conn)
    summary['edges'] = get_edgeinfo(conn)
    summary['lanes'] = get_laneinfo(conn)
    summary['traffic_lights'] = get_traffic_light_info(conn)
    summary['incoming_edges'] = {}
    summary['outgoing_edges'] = {}
    for junction in summary['junctions'].keys():
        incoming, outgoing = get_incoming_outgoing_edges(conn, junction)
        summary['incoming_edges'][junction] = incoming
        summary['outgoing_edges'][junction] = outgoing
    return summary