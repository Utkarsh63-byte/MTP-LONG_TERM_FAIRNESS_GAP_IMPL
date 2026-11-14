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
  Session: ['city', 'city_name', 'algorithm', 'algorithm_name', 'speed', 'running', 'loading',
    't', 'clock', 'sim_iso', 'currency', 'traffic', 'surge', 'persona_ids',
    'demo_start_t', 'n_drivers', 'dispatch_interval_s', 'offer_timeout_s',
    'spotlight', 'suggested_pickup'],
  Search: ['query', 'city', 'results', 'online'],
  SearchResult: ['name', 'label', 'lat', 'lon', 'kind', 'source', 'node_id', 'zone', 'in_area'],
  Quote: ['fare', 'currency', 'distance_km', 'duration_min', 'pickup_eta_min',
    'traffic_factor', 'pickup', 'dropoff', 'pickup_zone', 'dropoff_zone'],
  Ride: ['id', 'status', 'manual', 'rider_name', 'pickup', 'dropoff',
    'requested_at', 'assigned_at', 'picked_at', 'dropped_at',
    'fare', 'currency', 'distance_km', 'duration_min', 'eta_min',
    'driver', 'decision_id', 'route'],
  DriverCard: ['id', 'name', 'car', 'colour', 'plate', 'rating', 'lat', 'lon', 'bearing', 'group'],
  Persona: ['id', 'name', 'persona', 'group', 'group_name', 'online', 'manual', 'status',
    'lat', 'lon', 'bearing', 'car', 'week', 'today', 'fleet', 'offer', 'ride', 'recent'],
  PersonaCar: ['car', 'colour', 'plate', 'rating'],
  PersonaWeek: ['hours', 'earnings', 'rate', 'busy_share', 'trips', 'scheduled_hours'],
  PersonaToday: ['hours', 'earnings', 'trips'],
  PersonaFleet: ['rate_avg', 'rate_ft', 'rate_pt'],
  RecentTrip: ['t', 'clock', 'ride_id', 'earn', 'from', 'to'],
  Offer: ['id', 'ride_id', 'driver_id', 'decision_id', 'pickup', 'dropoff',
    'pickup_km', 'pickup_min', 'trip_km', 'trip_min', 'earn', 'fare',
    'traffic_factor', 'expires_in_s', 'trip_value', 'deadhead_cost'],
  Decision: ['id', 't', 'clock', 'ride_id', 'algorithm', 'algorithm_name', 'chosen_driver_id',
    'chosen_name', 'candidates', 'counterfactual', 'explanation', 'spotlight'],
  Counterfactual: ['algorithm', 'algorithm_name', 'chosen_driver_id', 'chosen_name', 'candidates'],
  Candidate: ['driver_id', 'name', 'group', 'pickup_km', 'pickup_min', 'value', 'pay_penalty',
    'access_penalty', 'future', 'score', 'hours_week', 'rate', 'busy_share', 'chosen'],
  Metrics: ['rate_ratio', 'rate_ft', 'rate_pt', 'rate_var', 'rate_within', 'rate_between',
    'gini_rate', 'util_var', 'idle_now', 'avg_wait_min', 'service_rate', 'total_value',
    'served', 'expired', 'waiting', 'online', 'busy', 'scatter', 'history'],
  Event: ['kind', 'ride_id', 'driver_id', 'decision_id', 'manual', 't', 'clock', 'text'],
  Compare: ['city', 'currency', 'a', 'b', 'a_name', 'b_name', 'hours', 'frames', 'scatter', 'summary'],
  CompareFrame: ['h', 'a', 'b'],
  CompareFramePart: ['rate_ratio', 'rate_between', 'value', 'served'],
  Results: ['city', 'currency', 'created', 'rows', 'notes', 'research_reference'],
  ResearchReference: ['source', 'unit', 'rows'],
  ResearchRow: ['method', 'total_utility', 'rate_group_ratio', 'rate_var_between', 'rate_var', 'util_var'],
  ResultRow: ['algorithm', 'name', 'family', 'total_value', 'rate_ratio', 'rate_between',
    'rate_var', 'gini_rate', 'util_var', 'util_adj_var', 'idle', 'service_rate',
    'served', 'rate_ft', 'rate_pt'],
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
export const CONTROL_ACTIONS = ['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'spotlight'];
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
