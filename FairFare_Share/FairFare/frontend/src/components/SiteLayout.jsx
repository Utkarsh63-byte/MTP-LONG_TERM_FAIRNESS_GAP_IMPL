import { NavLink, Link } from 'react-router-dom';
import { Wordmark } from './Wordmark';
import { DemoPill } from './DemoPill';
import { useHref } from '../api/backend';

const LINKS = [
  { to: '/', label: 'Live demo', end: true },
  { to: '/compare', label: 'Compare' },
  { to: '/learn', label: 'Learn' },
  { to: '/results', label: 'Results' },
];

/** Light shell for Home, Compare, Learn and Results. */
export function SiteLayout({ children, wide = false }) {
  const href = useHref();
  return (
    <div className="min-h-dvh bg-paper text-neutral-950">
      <header className="sticky top-0 z-40 border-b border-black/[0.06] bg-paper/85 backdrop-blur-md">
        <div className={`mx-auto flex h-16 items-center justify-between gap-4 px-5 sm:px-8 ${wide ? 'max-w-7xl' : 'max-w-6xl'}`}>
          <Link to={href('/')} className="rounded-lg" aria-label="FairFare home">
            <Wordmark size="sm" />
          </Link>
          <nav className="flex items-center gap-1 text-[14px] font-medium">
            {LINKS.map((l) => (
              <NavLink
                key={l.to}
                to={href(l.to)}
                end={l.end}
                className={({ isActive }) => `rounded-full px-3 py-1.5 transition-colors ${isActive ? 'bg-neutral-950 text-white' : 'text-neutral-600 hover:bg-black/[0.05] hover:text-neutral-950'} ${l.to === '/' ? 'hidden sm:inline-flex' : ''}`}
              >
                {l.label}
              </NavLink>
            ))}
            <span className="ml-2 hidden md:inline-flex"><DemoPill /></span>
          </nav>
        </div>
      </header>
      <main className={`mx-auto px-5 pb-24 sm:px-8 ${wide ? 'max-w-7xl' : 'max-w-6xl'}`}>{children}</main>
      <footer className="border-t border-black/[0.06] py-8 text-center text-[12px] text-neutral-500">
        FairFare · Every hour counts · an M.Tech thesis demo on fair ride-hailing dispatch
      </footer>
    </div>
  );
}

export function PageHeader({ eyebrow, title, children, right }) {
  return (
    <div className="flex flex-col gap-5 pb-8 pt-12 sm:flex-row sm:items-end sm:justify-between">
      <div className="max-w-2xl">
        {eyebrow && <div className="mb-2 text-[12px] font-semibold uppercase tracking-[0.14em] text-accent-600">{eyebrow}</div>}
        <h1 className="text-[40px] font-extrabold leading-[1.05] tracking-[-0.035em] sm:text-[48px]">{title}</h1>
        {children && <p className="mt-3 text-[17px] leading-relaxed text-neutral-600">{children}</p>}
      </div>
      {right}
    </div>
  );
}

export function Card({ children, className = '', as: As = 'section', ...rest }) {
  return (
    <As className={`rounded-3xl bg-white p-6 shadow-[0_1px_2px_rgba(0,0,0,0.04),0_8px_28px_-12px_rgba(0,0,0,0.1)] ring-1 ring-black/[0.05] ${className}`} {...rest}>
      {children}
    </As>
  );
}

export function EmptyState({ icon: Icon, title, children, action }) {
  return (
    <div className="flex flex-col items-center rounded-3xl border border-dashed border-black/10 bg-white/60 px-6 py-16 text-center">
      {Icon && <div className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-neutral-100"><Icon size={22} className="text-neutral-500" /></div>}
      <h3 className="text-[18px] font-bold tracking-tight">{title}</h3>
      {children && <p className="mt-2 max-w-md text-[14px] leading-relaxed text-neutral-500">{children}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
