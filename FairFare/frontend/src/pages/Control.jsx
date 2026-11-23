import { useCallback, useMemo, useState } from 'react';
import { CloudRain, Clock4, UserRoundSearch, AlertTriangle } from 'lucide-react';
import {
  useAsync, useBackend, useCityGeo, useConnection, useLive, useLiveState, useMode, useSession, useStoreApi,
} from '../api/backend';
import { REPOSITION_EVENTS } from '../api/contract';
import { CityMap } from '../map/CityMap';
import { Overlay } from '../components/Overlay';
import { DecisionLoader } from '../components/DecisionSheet';
import { LoadingOverlay } from '../components/LoadingOverlay';
import { ErrorBox } from '../components/ErrorBox';
import { Spinner } from '../components/Skeleton';
import { GROUPS, firstName } from '../lib/format';
import { TopBar } from './control/TopBar';
import { EarningsScatter, EventFeed, KpiGrid, Panel, RatioChart, riderRideIds } from './control/Panels';
import { StoryOverlay } from './control/StoryOverlay';
import { REPO_COLOR, RepositionDecisionView, RepositionPanel } from './control/Reposition';

const STORIES = [
  { name: 'ramesh-or-suresh', label: 'Ramesh or Suresh?', icon: Clock4 },
  { name: 'rush-hour', label: 'Rush hour', icon: CloudRain },
  { name: 'mohan-waiting', label: 'Mohan waiting', icon: UserRoundSearch },
];

const selMetrics = (s) => s.metrics;
const selEvents = (s) => s.events;
const selStory = (s) => s.story;
const selRides = (s) => s.rides;

export default function Control() {
  const backend = useBackend();
  const store = useStoreApi();
  useLive('control');
  const { session, error: sessionError, retry } = useSession();
  const connection = useConnection();
  const metrics = useLiveState(selMetrics);
  const events = useLiveState(selEvents);
  const story = useLiveState(selStory);
  const rides = useLiveState(selRides);
  const riderRides = useMemo(() => riderRideIds(events, rides), [events, rides]);
  const geo = useCityGeo(session?.city);
  const algos = useAsync(() => (session?.city ? backend.algorithms(session.city) : Promise.resolve(null)), [backend, session?.city]);
  const personas = useAsync(() => (session?.city ? backend.personas() : Promise.resolve([])), [backend, session?.city]);
  const currency = session?.currency ?? '$';

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const control = useCallback(async (action, value) => {
    setBusy(true);
    setError(null);
    try {
      const s = await backend.control(action, value);
      store.dispatch({ type: 'session', session: s });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }, [backend, store]);

  const [storyBusy, setStoryBusy] = useState(null);
  const runStory = async (name) => {
    setStoryBusy(name);
    setError(null);
    try {
      const st = await backend.scenario(name);
      store.dispatch({ type: 'story', story: st });
    } catch (e) {
      setError(e);
    } finally {
      setStoryBusy(null);
    }
  };

  const [why, setWhy] = useState(null);
  const [repoWhy, setRepoWhy] = useState(null);
  const [showRequests, setShowRequests] = useState(false);
  const [showMoves, setShowMoves] = useState(false);
  const { isMock } = useMode();
  const feed = useMemo(() => (showMoves ? events : events.filter((e) => !REPOSITION_EVENTS.includes(e.kind))), [events, showMoves]);

  const labels = useMemo(() => {
    const out = {};
    for (const p of personas.data ?? []) out[p.id] = firstName(p.name);
    for (const d of story?.drivers ?? []) out[d.id] = firstName(d.name);
    return out;
  }, [personas.data, story]);
  const highlight = useMemo(() => [...new Set([...(session?.persona_ids ?? []), ...(story?.drivers ?? []).map((d) => d.id)])], [session?.persona_ids, story]);
  const focus = story?.center ? { center: story.center, zoom: 14.3, key: `${story.name}:${story.t}` } : null;

  return (
    <div className="dark flex min-h-dvh flex-col bg-ink text-white xl:h-dvh xl:overflow-hidden">
      <TopBar session={session} algorithms={algos.data} connection={connection} onControl={control} busy={busy} />

      {(error || (sessionError && !session)) && (
        <div className="px-5 pt-3">
          <ErrorBox theme="dark" error={error || sessionError} onRetry={error ? () => setError(null) : retry} title={error ? 'That did not work' : 'The live session is not available'} />
        </div>
      )}

      <div className="flex flex-1 flex-col xl:min-h-0 xl:flex-row">
        <div className="relative h-[60vh] min-h-[380px] xl:h-auto xl:min-h-0 xl:flex-1">
          {geo.data ? (
            <CityMap
              theme="dark"
              geo={geo.data}
              cars="all"
              carStyle="group"
              highlight={highlight}
              labels={labels}
              requests
              assignLines
              repositions
              focus={focus}
            />
          ) : (
            <div className="skeleton-dark absolute inset-0" />
          )}

          <StoryOverlay story={story} currency={currency} onClose={() => store.dispatch({ type: 'clearStory' })} />

          <div className="pointer-events-none absolute bottom-4 left-4 z-10 flex flex-col items-start gap-2">
            <div className="pointer-events-auto flex items-center gap-3 rounded-xl bg-ink-2/90 px-3 py-2 text-[11.5px] text-white/70 ring-1 ring-white/[0.08] backdrop-blur">
              {GROUPS.map((g) => (
                <span key={g.id} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full" style={{ background: g.color }} />{g.name}</span>
              ))}
              <span className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-accent ring-2 ring-accent/30" />Waiting rider</span>
              <span className="inline-flex items-center gap-1.5" title="Dimmed cars are idle; a ring and a dashed path mark a car repositioning to the outlined zone">
                <span className="h-2.5 w-2.5 rounded-full ring-2" style={{ background: 'transparent', boxShadow: `0 0 0 2px ${REPO_COLOR}` }} />Repositioning
              </span>
            </div>
            <div className="pointer-events-auto flex flex-wrap items-center gap-1.5 rounded-2xl bg-ink-2/90 p-1.5 ring-1 ring-white/[0.08] backdrop-blur">
              <span className="px-2 text-[10.5px] font-bold uppercase tracking-[0.12em] text-white/45">Stories</span>
              {STORIES.map((s) => (
                <button key={s.name} type="button" onClick={() => runStory(s.name)} disabled={!session || Boolean(storyBusy)}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-white/[0.06] px-3 py-2 text-[12.5px] font-semibold transition hover:bg-white/[0.12] disabled:opacity-60">
                  {storyBusy === s.name ? <Spinner size={13} /> : <s.icon size={14} className="text-accent" />}
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          {connection !== 'open' && connection !== 'idle' && (
            <div className="absolute right-4 top-4 z-10 inline-flex items-center gap-2 rounded-full bg-amber-400/15 px-3 py-1.5 text-[12px] font-semibold text-amber-200 ring-1 ring-amber-300/25">
              <AlertTriangle size={13} /> Reconnecting to the city…
            </div>
          )}
        </div>

        <aside className="grid w-full shrink-0 content-start gap-2.5 border-t border-white/[0.07] p-3 md:grid-cols-2 xl:flex xl:w-[410px] xl:flex-col xl:overflow-y-auto xl:border-l xl:border-t-0 no-scrollbar">
          <KpiGrid metrics={metrics} currency={currency} />
          <RepositionPanel session={session} metrics={metrics} events={events} onControl={control} busy={busy}
            isMock={isMock} currency={currency} onWhy={(id) => setRepoWhy(id)} />
          <RatioChart metrics={metrics} session={session} />
          <EarningsScatter metrics={metrics} session={session} labels={labels} currency={currency} />
          <Panel
            title="Live events"
            className="xl:min-h-[300px]"
            right={(
              <span className="flex items-center gap-3">
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-white/55">
                  <input type="checkbox" checked={showMoves} onChange={(e) => setShowMoves(e.target.checked)} className="accent-emerald-500" />
                  moves
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5 text-[11px] text-white/55">
                  <input type="checkbox" checked={showRequests} onChange={(e) => setShowRequests(e.target.checked)} className="accent-emerald-500" />
                  show new requests
                </label>
              </span>
            )}
          >
            <div className="max-h-[360px] overflow-y-auto pr-1 no-scrollbar">
              <EventFeed events={feed} riderRides={riderRides} hideRequests={!showRequests}
                onWhy={(e) => (REPOSITION_EVENTS.includes(e.kind) ? setRepoWhy(e.decision_id) : setWhy(e))} />
            </div>
          </Panel>
        </aside>
      </div>

      <Overlay open={why != null} onClose={() => setWhy(null)} side="right" theme="dark" label="Decision">
        {why && <DecisionLoader id={why.decision_id} currency={currency} theme="dark" onClose={() => setWhy(null)} />}
      </Overlay>

      <Overlay open={repoWhy != null} onClose={() => setRepoWhy(null)} side="right" theme="dark" label="Repositioning decision">
        {repoWhy != null && <RepositionDecisionView id={repoWhy} currency={currency} onClose={() => setRepoWhy(null)} />}
      </Overlay>

      <LoadingOverlay session={session} theme="dark" className="fixed" />
    </div>
  );
}
