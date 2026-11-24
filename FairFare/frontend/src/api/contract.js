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
  // fair_means: what the rule calls fair; matching: how it pairs requests and drivers in a batch
  Algorithm: ['id', 'name', 'family', 'short', 'gaps', 'model', 'trained', 'available',
    'fair_means', 'matching'],
  // driver_share = drivers' share of the fare. A live session starts at the city's local time:
  // timezone (IANA name), local_start (the city's wall clock then, ISO with offset; null for a
  // fixed week), data_window ([first day, day after the last] of the data it replays)
  Session: ['city', 'city_name', 'algorithm', 'algorithm_name', 'speed', 'running', 'loading',
    't', 'clock', 'sim_iso', 'currency', 'traffic', 'surge', 'persona_ids',
    'demo_start_t', 'n_drivers', 'dispatch_interval_s', 'offer_timeout_s',
    'suggested_pickup', 'driver_share', 'timezone', 'local_start', 'data_window', 'reposition'],
  // Session.reposition: the repositioning layer (where free drivers wait). mode off | rl | dqn
  // (rl: the learned Q-table, dqn: the Double DQN); model: the learned model behind the mode,
  // {kind: 'qtable', episodes, states_visited, ...} or {kind: 'dqn', episodes, parameters, ...}
  RepositionInfo: ['mode', 'modes', 'trained', 'model'],
  RepositionMode: ['id', 'name', 'available'],
  Search: ['query', 'city', 'results', 'online'],
  // outside_km: straight-line km beyond the service area; pickups only inside it,
  // drop-offs up to 30 km outside (CONTRACTS 6.2 rule 14)
  SearchResult: ['name', 'label', 'lat', 'lon', 'kind', 'source', 'node_id', 'zone', 'in_area',
    'outside_km', 'can_pickup', 'can_dropoff'],
  Quote: ['fare', 'currency', 'distance_km', 'duration_min', 'pickup_eta_min',
    'traffic_factor', 'pickup', 'dropoff', 'pickup_zone', 'dropoff_zone',
    'dropoff_outside_km', 'driver_pay', 'driver_share'],
  Ride: ['id', 'status', 'manual', 'rider_name', 'pickup', 'dropoff',
    'requested_at', 'assigned_at', 'picked_at', 'dropped_at',
    'fare', 'currency', 'distance_km', 'duration_min', 'eta_min',
    'driver', 'decision_id', 'route', 'dropoff_outside_km'],
  DriverCard: ['id', 'name', 'car', 'colour', 'plate', 'rating', 'lat', 'lon', 'bearing', 'group'],
  Persona: ['id', 'name', 'persona', 'group', 'group_name', 'online', 'manual', 'status',
    'lat', 'lon', 'bearing', 'car', 'week', 'today', 'fleet', 'offer', 'ride', 'recent', 'reposition'],
  // Persona.reposition while the driver is repositioning (else null)
  PersonaReposition: ['decision_id', 'from_name', 'to_name', 'to_zone', 'km', 'minutes', 'eta_min', 'reason'],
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
    'chosen_name', 'candidates', 'counterfactual', 'explanation'],
  Counterfactual: ['algorithm', 'algorithm_name', 'chosen_driver_id', 'chosen_name', 'candidates'],
  // rate = value per hour so far (what the rule balances); pay_rate = take-home pay per hour so far;
  // rider = FairFare + riders' rider term (0 for every other rule); score = value - pay_penalty
  // - access_penalty + future + rider
  Candidate: ['driver_id', 'name', 'group', 'pickup_km', 'pickup_min', 'value', 'pay_penalty',
    'access_penalty', 'future', 'rider', 'score', 'hours_week', 'rate', 'pay_rate', 'busy_share', 'chosen'],
  // rate_* = value per hour (the thesis measure the rules balance); pay_* = take-home pay per hour
  Metrics: ['rate_ratio', 'rate_ft', 'rate_pt', 'rate_var', 'rate_within', 'rate_between',
    'gini_rate', 'util_var', 'idle_now', 'avg_wait_min', 'service_rate', 'total_value',
    'served', 'expired', 'waiting', 'online', 'busy', 'scatter', 'history',
    'pay_ratio', 'pay_ft', 'pay_pt', 'reposition'],
  // Metrics.reposition: since the session started (idle_share: idle time / online time)
  RepositionStats: ['mode', 'moving', 'started', 'arrived', 'interrupted', 'cancelled', 'decisions',
    'stays', 'km', 'minutes', 'cost', 'idle_share', 'idle_min_per_hour', 'coverage_requests',
    'coverage_demand', 'avg_pickup_km'],
  // GET /api/repositioning and /api/repositioning/decisions/{id}
  RepositionView: ['mode', 'trained', 'model', 'stats', 'decisions'],
  RepositionDecision: ['id', 't', 'clock', 'driver_id', 'name', 'group', 'mode', 'action', 'from_zone',
    'from_name', 'to_zone', 'to_name', 'km', 'minutes', 'reason', 'state', 'options', 'outcome', 'ride_id',
    'arrive_t'],
  RepositionOption: ['action', 'zone', 'name', 'km', 'minutes', 'cost', 'demand', 'opportunity', 'q',
    'visits', 'feasible', 'chosen'],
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
  WsTick: ['type', 't', 'clock', 'speed', 'running', 'algorithm', 'drivers', 'rides', 'metrics', 'events',
    'repositions'],
  WsRide: ['type', 'ride'],
  WsPersona: ['type', 'driver'],
  WsStory: ['type', 'story'],
};

/** LatLon is {lat, lon} with an optional name. */
export const LATLON_REQUIRED = ['lat', 'lon'];
export const LATLON_OPTIONAL = ['name'];

export const RIDE_STATUSES = ['searching', 'offered', 'arriving', 'on_trip', 'completed', 'cancelled', 'expired'];
export const RIDE_DONE = ['completed', 'cancelled', 'expired'];
export const PERSONA_STATUSES = ['offline', 'idle', 'offered', 'to_pickup', 'on_trip', 'repositioning'];
export const EVENT_KINDS = ['requested', 'assigned', 'offer', 'accepted', 'declined', 'picked_up',
  'completed', 'expired', 'cancelled', 'reposition', 'reposition_arrived', 'reposition_stopped'];
export const REPOSITION_EVENTS = ['reposition', 'reposition_arrived', 'reposition_stopped'];
export const REPOSITION_MODES = ['off', 'rl', 'dqn'];
// what the server calls each mode (fairfare.reposition.core.MODE_NAMES)
export const REPOSITION_MODE_NAMES = { off: 'Off', rl: 'RL: Q-table', dqn: 'RL: Double DQN' };
export const STORIES = ['ramesh-or-suresh', 'rush-hour', 'mohan-waiting'];
export const CONTROL_ACTIONS = ['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'reposition'];
export const FAMILY_ORDER = ['apps', 'paper', 'yours', 'new'];

// tick rows
// drivers: [id, lat, lon, status, bearing, group, persona]
export const TICK_DRIVER = { id: 0, lat: 1, lon: 2, status: 3, bearing: 4, group: 5, persona: 6 };
export const TICK_DRIVER_STATUS = { 1: 'idle', 2: 'to_pickup', 3: 'on_trip', 4: 'offered', 5: 'repositioning' };
export const REPOSITIONING = 5;
// repositions: [driver_id, destination zone, path [[lon, lat], ...], arrival t]
export const TICK_REPOSITION = { driver: 0, zone: 1, path: 2, arrive: 3 };
// rides: [ride_id, status, plat, plon, dlat, dlon, driver_id]
export const TICK_RIDE = { id: 0, status: 1, plat: 2, plon: 3, dlat: 4, dlon: 5, driver: 6 };
export const TICK_RIDE_STATUS = { 0: 'waiting', 1: 'offered', 2: 'arriving', 3: 'on_trip' };
