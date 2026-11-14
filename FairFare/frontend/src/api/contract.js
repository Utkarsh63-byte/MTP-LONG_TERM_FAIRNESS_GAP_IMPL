// Payload keys from docs/CONTRACTS.md section 7 (REST shapes and WebSocket
// messages). The mock backend is tested against these lists, and the UI only
// reads keys that appear here.

export const SHAPES = {
  Health: ['ok', 'app'],
  City: ['id', 'name', 'country', 'kind', 'description', 'currency', 'center', 'zoom',
    'n_nodes', 'n_drivers', 'limitations', 'source', 'source_url', 'trained'],
  Geo: ['city', 'zones', 'nodes', 'places', 'center', 'zoom', 'bbox'],
  GeoNode: ['node_id', 'name', 'lat', 'lon'],
  Place: ['name', 'lat', 'lon', 'node_id', 'kind'],
  Algorithm: ['id', 'name', 'family', 'short', 'gaps', 'model', 'trained', 'available'],
  // spotlight = the "Demo focus" switch; focus_ids = the demo drivers plus drivers open in a
  // Driver tab; guarantee = "Never leave a rider waiting"; driver_share = drivers' share of the fare
  Session: ['city', 'city_name', 'algorithm', 'algorithm_name', 'speed', 'running', 'loading',
    't', 'clock', 'sim_iso', 'currency', 'traffic', 'surge', 'persona_ids',
    'demo_start_t', 'n_drivers', 'dispatch_interval_s', 'offer_timeout_s',
    'spotlight', 'suggested_pickup', 'guarantee', 'focus_ids', 'driver_share'],
  Search: ['query', 'city', 'results', 'online'],
  // outside_km: straight-line km beyond the service area; pickups only inside it,
  // drop-offs up to 30 km outside (CONTRACTS 6.2 rule 14)
  SearchResult: ['name', 'label', 'lat', 'lon', 'kind', 'source', 'node_id', 'zone', 'in_area',
    'outside_km', 'can_pickup', 'can_dropoff'],
  Quote: ['fare', 'currency', 'distance_km', 'duration_min', 'pickup_eta_min',
    'traffic_factor', 'pickup', 'dropoff', 'pickup_zone', 'dropoff_zone',
    'dropoff_outside_km', 'driver_pay', 'driver_share'],
  // searching_among: the demo-focus drivers who can reach a searching rider-tab ride (null = everyone competes)
  Ride: ['id', 'status', 'manual', 'rider_name', 'pickup', 'dropoff',
    'requested_at', 'assigned_at', 'picked_at', 'dropped_at',
    'fare', 'currency', 'distance_km', 'duration_min', 'eta_min',
    'driver', 'decision_id', 'route', 'dropoff_outside_km', 'searching_among'],
  DriverCard: ['id', 'name', 'car', 'colour', 'plate', 'rating', 'lat', 'lon', 'bearing', 'group'],
  Persona: ['id', 'name', 'persona', 'group', 'group_name', 'online', 'manual', 'status',
    'lat', 'lon', 'bearing', 'car', 'week', 'today', 'fleet', 'offer', 'ride', 'recent'],
  // GET /api/drivers: every driver, for the Driver tab's picker (pay_* = take-home pay)
  DriverSummary: ['id', 'name', 'group', 'group_name', 'status', 'online', 'manual', 'persona',
    'zone', 'hours_week', 'pay_week', 'pay_rate', 'trips', 'car', 'rating'],
  // GET /api/suggestions: the busiest destinations from a point's zone at this weekday and hour
  Suggestion: ['name', 'lat', 'lon', 'kind', 'zone', 'rides_per_hour'],
  PersonaCar: ['car', 'colour', 'plate', 'rating'],
  PersonaWeek: ['hours', 'earnings', 'rate', 'busy_share', 'trips', 'scheduled_hours'],
  PersonaToday: ['hours', 'earnings', 'trips'],
  PersonaFleet: ['rate_avg', 'rate_ft', 'rate_pt'],
  RecentTrip: ['t', 'clock', 'ride_id', 'earn', 'from', 'to'],
  // earn = driver_share x fare: the driver's pay (> 0); dispatch_value = trip_value - deadhead_cost:
  // the rule's score (can be negative). CONTRACTS 6.2 rule 11.
  Offer: ['id', 'ride_id', 'driver_id', 'decision_id', 'pickup', 'dropoff',
    'pickup_km', 'pickup_min', 'trip_km', 'trip_min', 'earn', 'fare',
    'traffic_factor', 'expires_in_s', 'driver_share', 'dispatch_value', 'trip_value', 'deadhead_cost'],
  Decision: ['id', 't', 'clock', 'ride_id', 'algorithm', 'algorithm_name', 'chosen_driver_id',
    'chosen_name', 'candidates', 'counterfactual', 'explanation', 'spotlight'],
  Counterfactual: ['algorithm', 'algorithm_name', 'chosen_driver_id', 'chosen_name', 'candidates'],
  // rate = value per hour so far (what the rule balances); pay_rate = take-home pay per hour so far
  Candidate: ['driver_id', 'name', 'group', 'pickup_km', 'pickup_min', 'value', 'pay_penalty',
    'access_penalty', 'future', 'score', 'hours_week', 'rate', 'pay_rate', 'busy_share', 'chosen'],
  // rate_* = value per hour (the thesis measure the rules balance); pay_* = take-home pay per hour
  Metrics: ['rate_ratio', 'rate_ft', 'rate_pt', 'rate_var', 'rate_within', 'rate_between',
    'gini_rate', 'util_var', 'idle_now', 'avg_wait_min', 'service_rate', 'total_value',
    'served', 'expired', 'waiting', 'online', 'busy', 'scatter', 'history',
    'pay_ratio', 'pay_ft', 'pay_pt'],
  Event: ['kind', 'ride_id', 'driver_id', 'decision_id', 'manual', 't', 'clock', 'text'],
  Compare: ['city', 'currency', 'a', 'b', 'a_name', 'b_name', 'hours', 'frames', 'scatter', 'summary'],
  CompareFrame: ['h', 'a', 'b'],
  CompareFramePart: ['rate_ratio', 'rate_between', 'value', 'served', 'pay_ratio'],
  Results: ['city', 'currency', 'created', 'rows', 'notes', 'research_reference'],
  ResearchReference: ['source', 'unit', 'rows'],
  ResearchRow: ['method', 'total_utility', 'rate_group_ratio', 'rate_var_between', 'rate_var', 'util_var'],
  // rate_* = value per hour (the thesis measure); pay_* = take-home pay (per hour, pay_total for the week)
  ResultRow: ['algorithm', 'name', 'family', 'total_value', 'rate_ratio', 'rate_between',
    'rate_var', 'gini_rate', 'util_var', 'util_adj_var', 'idle', 'service_rate',
    'served', 'rate_ft', 'rate_pt', 'pay_ratio', 'pay_ft', 'pay_pt', 'pay_total'],
  Learn: ['situation', 'concepts', 'algorithms', 'td_demo'],
  Concept: ['id', 'title', 'text', 'formula'],
  LearnAlgorithm: ['id', 'name', 'family', 'how', 'formula', 'strengths', 'weaknesses',
    'paper', 'choice', 'choice_name', 'steps', 'verdict'],
  LearnStep: ['title', 'text', 'rows'],
  Story: ['name', 'title', 'text', 'center', 't', 'clock', 'drivers', 'rider', 'decisions', 'ride_id'],
  StoryDriver: ['id', 'name', 'group', 'hours', 'earnings', 'rate', 'busy_share', 'pickup_km'],
  // WebSocket messages (server -> client)
  WsSession: ['type', 'session'],
  WsTick: ['type', 't', 'clock', 'speed', 'running', 'algorithm', 'drivers', 'rides', 'metrics', 'events'],
  WsRide: ['type', 'ride'],
  WsPersona: ['type', 'driver'],
  WsStory: ['type', 'story'],
};

/** LatLon is {lat, lon} with an optional name. */
export const LATLON_REQUIRED = ['lat', 'lon'];
export const LATLON_OPTIONAL = ['name'];

export const RIDE_STATUSES = ['searching', 'offered', 'arriving', 'on_trip', 'completed', 'cancelled', 'expired'];
export const RIDE_DONE = ['completed', 'cancelled', 'expired'];
export const PERSONA_STATUSES = ['offline', 'idle', 'offered', 'to_pickup', 'on_trip'];
export const EVENT_KINDS = ['requested', 'assigned', 'offer', 'accepted', 'declined', 'picked_up',
  'completed', 'expired', 'cancelled'];
export const STORIES = ['friday-6pm', 'rush-hour', 'mohan-waiting'];
export const CONTROL_ACTIONS = ['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'spotlight', 'guarantee'];
/** Rider-tab rides compete only among the demo drivers this long (CONTRACTS 6.2 rule 9). */
export const SPOTLIGHT_FALLBACK_S = 60;
export const FAMILY_ORDER = ['apps', 'paper', 'yours', 'new'];

// tick rows
// drivers: [id, lat, lon, status, bearing, group, persona]
export const TICK_DRIVER = { id: 0, lat: 1, lon: 2, status: 3, bearing: 4, group: 5, persona: 6 };
export const TICK_DRIVER_STATUS = { 1: 'idle', 2: 'to_pickup', 3: 'on_trip', 4: 'offered' };
// rides: [ride_id, status, plat, plon, dlat, dlon, driver_id]
export const TICK_RIDE = { id: 0, status: 1, plat: 2, plon: 3, dlat: 4, dlon: 5, driver: 6 };
export const TICK_RIDE_STATUS = { 0: 'waiting', 1: 'offered', 2: 'arriving', 3: 'on_trip' };
