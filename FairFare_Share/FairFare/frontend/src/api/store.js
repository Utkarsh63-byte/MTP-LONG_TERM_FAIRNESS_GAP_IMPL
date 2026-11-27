// The live store: the latest session, tick (drivers, rides), metrics, events,
// personas, rides and story. A plain reducer plus a tiny external store that
// React reads with useSyncExternalStore (see backend.jsx).

export const MAX_EVENTS = 120;

export const initialState = {
  session: null,
  tick: null, // {t, clock, speed, running, algorithm, drivers, rides, at}
  metrics: null, // last non-null Metrics
  events: [], // newest first
  personas: {}, // id -> Persona
  rides: {}, // id -> Ride
  story: null,
  connection: 'idle', // idle | connecting | open | closed
};

export function reducer(state, action) {
  switch (action.type) {
    case 'session':
      return { ...state, session: action.session };

    case 'tick': {
      const { type, metrics, events, ...rest } = action;
      const tick = { ...rest, at: action.at ?? 0 };
      let nextEvents = state.events;
      if (events && events.length) {
        nextEvents = [...events].reverse().concat(state.events).slice(0, MAX_EVENTS);
      }
      const session = state.session
        ? { ...state.session, t: rest.t, clock: rest.clock, speed: rest.speed, running: rest.running }
        : state.session;
      return {
        ...state,
        tick,
        session,
        metrics: metrics ?? state.metrics,
        events: nextEvents,
      };
    }

    case 'ride':
      return { ...state, rides: { ...state.rides, [action.ride.id]: action.ride } };

    case 'persona':
      return { ...state, personas: { ...state.personas, [action.driver.id]: action.driver } };

    case 'story':
      return { ...state, story: action.story };

    case 'clearStory':
      return { ...state, story: null };

    case 'connection':
      return state.connection === action.status ? state : { ...state, connection: action.status };

    case 'reset':
      return { ...initialState, session: state.session, connection: state.connection };

    default:
      return state;
  }
}

export function createStore(red = reducer, init = initialState) {
  let state = init;
  const subs = new Set();
  return {
    getState: () => state,
    dispatch(action) {
      const next = red(state, action);
      if (next === state) return;
      state = next;
      for (const fn of [...subs]) fn();
    },
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
  };
}
