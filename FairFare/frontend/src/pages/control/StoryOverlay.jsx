import { BookOpenText, X } from 'lucide-react';
import { DecisionView } from '../../components/DecisionSheet';
import { StoryDriversTable } from './Panels';

function Column({ title, tone, decision, currency }) {
  return (
    <div className="min-w-0 rounded-2xl bg-white/[0.04] p-3.5 ring-1 ring-white/[0.07]">
      <div className="mb-2 flex items-center gap-2">
        <span className="h-2 w-2 rounded-full" style={{ background: tone }} />
        <span className="text-[11.5px] font-bold uppercase tracking-[0.08em] text-white/60">{title}</span>
      </div>
      <div className="mb-2 text-[17px] font-bold tracking-tight">Sends {decision.chosen_name}</div>
      <DecisionView decision={{ ...decision, counterfactual: null }} currency={currency} theme="dark" compact maxRows={4} />
    </div>
  );
}

/** The story: title, text and the two rules' decisions side by side. */
export function StoryOverlay({ story, currency, onClose }) {
  if (!story) return null;
  return (
    <div data-story data-testid="story" className="pointer-events-auto absolute left-4 right-4 top-4 z-20 max-h-[calc(100%-2rem)] max-w-[820px] animate-pop overflow-y-auto rounded-3xl bg-ink-2/95 p-5 shadow-[0_30px_80px_-20px_rgba(0,0,0,0.8)] ring-1 ring-white/10 backdrop-blur-md no-scrollbar">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.12em] text-accent">
            <BookOpenText size={13} /> Story · {story.clock}
          </div>
          <h2 className="mt-1 text-[22px] font-bold leading-tight tracking-tight">{story.title}</h2>
        </div>
        <button type="button" aria-label="Close story" onClick={onClose} className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/[0.07] transition hover:bg-white/[0.14]">
          <X size={18} />
        </button>
      </div>
      <p data-testid="story-text" className="mt-2 text-[14px] leading-relaxed text-white/75">{story.text}</p>
      {story.drivers?.length > 0 && <div data-testid="story-drivers" className="mt-3"><StoryDriversTable drivers={story.drivers} currency={currency} /></div>}
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        {story.decisions?.kang && <Column title="Old rule · equal weekly totals of value" tone="#94A3B8" decision={story.decisions.kang} currency={currency} />}
        {story.decisions?.ours && <Column title="FairFare · equal value per hour" tone="#10B981" decision={story.decisions.ours} currency={currency} />}
      </div>
    </div>
  );
}
