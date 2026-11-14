import { groupColor, initials } from '../lib/format';

export function Avatar({ name, group, size = 44, ring = false, dark = false, className = '' }) {
  const tint = group != null ? groupColor(group) : null;
  return (
    <span
      className={`relative inline-flex shrink-0 select-none items-center justify-center rounded-full font-semibold tracking-tight ${className}`}
      style={{
        width: size,
        height: size,
        fontSize: Math.round(size * 0.36),
        background: dark ? '#1F2833' : tint ? `${tint}1A` : '#F1F1EF',
        color: dark ? '#F3F4F6' : tint || '#171717',
        boxShadow: ring && tint ? `0 0 0 2px ${dark ? '#0B0F14' : '#fff'}, 0 0 0 4px ${tint}` : undefined,
      }}
    >
      {initials(name)}
    </span>
  );
}

export function GroupDot({ group, size = 8, className = '' }) {
  return (
    <span
      aria-hidden
      className={`inline-block shrink-0 rounded-full ${className}`}
      style={{ width: size, height: size, background: groupColor(group) }}
    />
  );
}
