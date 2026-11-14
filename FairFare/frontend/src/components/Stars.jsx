import { useState } from 'react';
import { Star } from 'lucide-react';

export function Stars({ value = 0, onChange, size = 34 }) {
  const [hover, setHover] = useState(0);
  const shown = hover || value;
  return (
    <div className="flex items-center justify-center gap-1.5" onMouseLeave={() => setHover(0)}>
      {[1, 2, 3, 4, 5].map((n) => (
        <button
          key={n}
          type="button"
          aria-label={`${n} star${n > 1 ? 's' : ''}`}
          aria-pressed={value >= n}
          onMouseEnter={() => setHover(n)}
          onClick={() => onChange?.(n)}
          className="rounded-full p-0.5 transition-transform duration-150 hover:scale-110 active:scale-95"
        >
          <Star
            size={size}
            strokeWidth={1.6}
            className="transition-colors"
            fill={shown >= n ? '#0A0A0A' : 'transparent'}
            color={shown >= n ? '#0A0A0A' : '#D4D4D4'}
          />
        </button>
      ))}
    </div>
  );
}
