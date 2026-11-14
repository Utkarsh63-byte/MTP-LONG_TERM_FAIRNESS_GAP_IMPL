// Which live events say "a rider's ride went to another driver" (Driver tab toast).

/**
 * Events in `fresh` where a rider-tab ride was assigned or offered to a driver
 * other than `myId`.
 *
 * An event's `manual` is true for a rider-tab ride, and also when the driver it
 * went to has a Driver tab open. So a ride whose `requested` event (in `known`,
 * the events this tab has seen) was not manual is a background ride and is
 * skipped. `riderRides` holds ride ids known to be rider-tab rides (the server
 * sends a ride message for each of them).
 */
export function ridesGoneElsewhere(fresh, myId, { known = fresh, riderRides = new Set() } = {}) {
  if (myId == null) return [];
  const background = new Set();
  for (const e of known) if (e.kind === 'requested' && !e.manual) background.add(e.ride_id);
  return fresh.filter((e) => (e.kind === 'assigned' || e.kind === 'offer')
    && e.driver_id != null && e.driver_id !== myId
    && (riderRides.has(e.ride_id) || (e.manual && !background.has(e.ride_id))));
}
