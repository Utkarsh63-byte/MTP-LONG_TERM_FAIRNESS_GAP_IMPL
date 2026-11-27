/** The FairFare mark: an F whose middle bar is the green "fair" line. */
export function LogoMark({ size = 28, dark = false }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden className="shrink-0">
      <rect width="64" height="64" rx="16" fill={dark ? '#fff' : '#0A0A0A'} />
      <path d="M21 46V18h23" fill="none" stroke={dark ? '#0A0A0A' : '#fff'} strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M21 32h15" fill="none" stroke="#10B981" strokeWidth="7" strokeLinecap="round" />
    </svg>
  );
}

export function Wordmark({ size = 'md', dark = false, className = '' }) {
  const s = { sm: [22, 'text-[17px]'], md: [28, 'text-[21px]'], lg: [44, 'text-[34px]'], xl: [64, 'text-[56px]'] }[size] ?? [28, 'text-[21px]'];
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <LogoMark size={s[0]} dark={dark} />
      <span className={`${s[1]} font-extrabold tracking-[-0.04em] ${dark ? 'text-white' : 'text-neutral-950'}`}>FairFare</span>
    </span>
  );
}
