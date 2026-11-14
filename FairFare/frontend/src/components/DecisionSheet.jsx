import { X, GitCompareArrows, Sparkles, UsersRound } from 'lucide-react';
import { useBackend, useAsync } from '../api/backend';
import { fmtHours, fmtKm, fmtNumber, fmtRate, firstName, groupName } from '../lib/format';
import { ScoreBar, ScoreLegend, scoreScale } from './ScoreBar';
import { GroupDot } from './Avatar';
import { ErrorBox } from './ErrorBox';
import { Skeleton } from './Skeleton';

function counterfactualText(decision) {
  const cf = decision.counterfactual;
  if (!cf) return null;
  const who = cf.algorithm === 'kang' ? 'The old rule' : /fairfare/i.test(cf.algorithm_name || '') || cf.algorithm === 'ours' ? 'FairFare' : cf.algorithm_name;
  const same = cf.chosen_driver_id === decision.chosen_driver_id;
  return { who, same, name: cf.chosen_name };
}

export const SCORE_LINE = 'Score = value − pay penalty − access penalty + future value. Value is the trip\'s worth minus the empty drive '
  + 'to the pickup; it is a dispatch score, not the driver\'s pay.';

/** Why a driver was chosen: the explanation, the other rule's choice and the candidates. */
export function DecisionView({ decision, currency = '$', theme = 'light', compact = false, maxRows }) {
  const dark = theme === 'dark';
  const cands = decision.candidates || [];
  const rows = maxRows ? cands.slice(0, maxRows) : cands;
  const scale = scoreScale(cands);
  const cf = counterfactualText(decision);
  const muted = dark ? 'text-white/55' : 'text-neutral-500';
  return (
    <div className={dark ? 'text-white' : 'text-neutral-900'}>
      {!compact && <p className={`-mt-2 mb-3 text-[12px] leading-snug ${muted}`}>{SCORE_LINE}</p>}
      {!compact && (
        <div className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className={`inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold ${dark ? 'bg-white/[0.07] text-white/80' : 'bg-neutral-100 text-neutral-700'}`}>
            <Sparkles size={12} strokeWidth={2.4} className="shrink-0 text-accent" />
            <span className="truncate">{decision.algorithm_name}</span>
          </span>
          {decision.spotlight && (
            <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-bold ${dark ? 'bg-accent/15 text-emerald-300' : 'bg-accent-50 text-emerald-800 ring-1 ring-emerald-100'}`}>
              <UsersRound size={12} strokeWidth={2.4} className="shrink-0" />
              <span>Demo focus</span>
            </span>
          )}
          <span className={`text-[11px] tabular ${muted}`}>{decision.clock} · ride #{decision.ride_id}</span>
        </div>
      )}
      <p className={`${compact ? 'text-[13px]' : 'text-[15px]'} leading-relaxed ${dark ? 'text-white/85' : 'text-neutral-800'}`}>{decision.explanation}</p>
      {decision.spotlight && (
        <p className={`mt-2 flex items-center gap-1.5 text-[12.5px] font-semibold ${dark ? 'text-emerald-300' : 'text-emerald-700'}`}>
          <UsersRound size={14} className="shrink-0" />
          <span>Only the demo drivers and drivers open in a Driver tab competed for this ride</span>
        </p>
      )}

      {cf && (
        <div className={`mt-3 flex items-start gap-2.5 rounded-2xl px-3.5 py-3 ${dark ? 'bg-white/[0.05]' : 'bg-neutral-50 ring-1 ring-neutral-200/70'}`}>
          <GitCompareArrows size={16} className={`mt-0.5 shrink-0 ${muted}`} />
          {cf.same ? (
            <p className={`text-[13px] ${dark ? 'text-white/80' : 'text-neutral-700'}`}>{cf.who} would have chosen the same driver.</p>
          ) : (
            <p className={`text-[13px] ${dark ? 'text-white/80' : 'text-neutral-700'}`}>
              {cf.who} would have chosen <strong className={dark ? 'text-white' : 'text-neutral-950'}>{cf.name}</strong>.
            </p>
          )}
        </div>
      )}

      {rows.length === 0 ? (
        <p className={`mt-4 text-sm ${muted}`}>No other driver was in reach.</p>
      ) : (
        <div className="mt-4">
          {/* two rows per candidate: the name across the table, then its numbers under the column heads */}
          <table className="w-full border-separate border-spacing-0 text-left">
            <thead>
              <tr className={`text-[10.5px] font-semibold uppercase tracking-wide ${muted}`}>
                <th scope="col" className="px-2 pb-1 font-semibold" title="Distance from the driver to the pickup">Pickup</th>
                <th scope="col" className="px-1 pb-1 text-right font-semibold"
                  title="Value per hour so far: trip worth minus empty drives, per hour online (what the rule balances)">Value/h</th>
                <th scope="col" className="px-1 pb-1 text-right font-semibold" title="Take-home pay per hour so far">Pay/h</th>
                <th scope="col" className="px-1 pb-1 text-right font-semibold" title="Hours online this week">Hours</th>
                <th scope="col" className="w-[36%] px-2 pb-1 font-semibold">Score</th>
              </tr>
            </thead>
            {rows.map((c) => {
              const bg = c.chosen ? (dark ? 'bg-accent/[0.1]' : 'bg-accent-50') : '';
              const chosen = c.chosen ? 'true' : 'false';
              const cell = `pb-2 text-[12px] tabular align-middle ${bg}`;
              return (
                <tbody key={c.driver_id}>
                  <tr data-chosen={chosen}>
                    <td colSpan={5} className={`rounded-t-xl px-2 pb-0.5 pt-2 ${bg}`}>
                      <div className="flex min-w-0 items-center gap-1.5">
                        <GroupDot group={c.group} />
                        <span className="sr-only">{groupName(c.group)}</span>
                        <span className={`truncate text-[13.5px] ${c.chosen ? 'font-bold' : 'font-semibold'}`}>{c.name}</span>
                        {c.chosen && (
                          <span className="shrink-0 rounded-full bg-accent px-1.5 py-px text-[9px] font-bold uppercase tracking-wide text-white">Chosen</span>
                        )}
                      </div>
                    </td>
                  </tr>
                  <tr data-testid="candidate-numbers" data-chosen={chosen}>
                    <td className={`rounded-bl-xl px-2 ${cell} ${muted}`}>{fmtKm(c.pickup_km)}</td>
                    <td className={`px-1 text-right font-semibold ${cell} ${dark ? 'text-white/90' : 'text-neutral-800'}`}>{fmtRate(c.rate, currency)}</td>
                    <td className={`px-1 text-right ${cell}`}>{fmtRate(c.pay_rate, currency)}</td>
                    <td className={`px-1 text-right ${cell} ${muted}`}>{fmtHours(c.hours_week)}</td>
                    <td className={`rounded-br-xl px-2 ${cell}`}>
                      <div className="flex items-center gap-2">
                        <div className="flex-1">
                          <ScoreBar value={c.value} pay={c.pay_penalty} access={c.access_penalty} future={c.future} scale={scale} theme={theme} />
                        </div>
                        <span className="w-9 shrink-0 text-right font-semibold">{fmtNumber(c.score, 1)}</span>
                      </div>
                    </td>
                  </tr>
                  <tr aria-hidden><td colSpan={5} className="h-1 p-0" /></tr>
                </tbody>
              );
            })}
          </table>
          {!compact && <div className="mt-2 px-1"><ScoreLegend theme={theme} /></div>}
        </div>
      )}
    </div>
  );
}

/** Loads a decision by id and shows it; used by the Rider sheet and the control room drawer. */
export function DecisionLoader({ id, currency, theme = 'light', onClose, fallbackName }) {
  const backend = useBackend();
  const { data, error, loading, reload } = useAsync(() => backend.decision(id), [backend, id]);
  const header = onClose !== undefined && (
    <DecisionHeader name={data?.chosen_name ?? fallbackName} onClose={onClose} theme={theme} />
  );
  if (loading && !data) {
    return (
      <div>
        {header}
        <div className="space-y-3">
          <Skeleton className="h-4 w-4/5" dark={theme === 'dark'} />
          <Skeleton className="h-4 w-3/5" dark={theme === 'dark'} />
          <Skeleton className="h-28 w-full" dark={theme === 'dark'} />
        </div>
      </div>
    );
  }
  if (error) return <div>{header}<ErrorBox error={error} onRetry={reload} theme={theme} title="Could not load this decision" /></div>;
  return <div>{header}<DecisionView decision={data} currency={currency} theme={theme} /></div>;
}

/** Title row used above a decision in sheets and drawers. */
export function DecisionHeader({ name, onClose, theme = 'light' }) {
  const dark = theme === 'dark';
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <div>
        <div className={`text-[12px] font-semibold uppercase tracking-wider ${dark ? 'text-white/45' : 'text-neutral-400'}`}>Decision</div>
        <h2 className="mt-0.5 text-[22px] font-bold leading-tight tracking-tight">Why {name ? firstName(name) : 'this driver'}?</h2>
      </div>
      {onClose && (
        <button type="button" onClick={onClose} aria-label="Close"
          className={`grid h-9 w-9 place-items-center rounded-full transition ${dark ? 'bg-white/[0.07] hover:bg-white/[0.12]' : 'bg-neutral-100 hover:bg-neutral-200'}`}>
          <X size={18} />
        </button>
      )}
    </div>
  );
}
