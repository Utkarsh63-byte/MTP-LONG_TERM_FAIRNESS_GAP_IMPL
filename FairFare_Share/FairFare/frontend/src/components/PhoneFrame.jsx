import { BatteryFull, SignalHigh, Wifi } from 'lucide-react';
import { splitClock } from '../lib/format';

/**
 * A phone (about 390 x 844) centred on a soft background; full screen on
 * narrow windows. The status bar shows the simulated time.
 */
export function PhoneFrame({ clock, children, statusDark = false, label }) {
  const { time } = splitClock(clock);
  return (
    <div className="ff-stage">
      <div className="ff-phone" aria-label={label}>
        <div className="ff-screen">{children}</div>
        <div className={`ff-statusbar ${statusDark ? 'text-white' : 'text-neutral-950'}`}>
          <span className="w-[72px] text-center text-[15px] font-semibold tabular tracking-tight">{time}</span>
          <span className="ff-island" />
          <span className="flex w-[72px] items-center justify-center gap-1">
            <SignalHigh size={16} strokeWidth={2.6} />
            <Wifi size={15} strokeWidth={2.6} />
            <BatteryFull size={20} strokeWidth={2} />
          </span>
        </div>
        <div className={`ff-homebar ${statusDark ? 'bg-white/80' : 'bg-neutral-950/80'}`} />
      </div>
    </div>
  );
}
