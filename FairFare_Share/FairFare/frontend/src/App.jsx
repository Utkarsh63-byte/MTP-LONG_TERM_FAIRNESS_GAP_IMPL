import { lazy, Suspense, useEffect, useState } from 'react';
import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import { BackendProvider } from './api/backend';
import { chooseBackend } from './api/client';
import { LogoMark } from './components/Wordmark';
import Home from './pages/Home';

const Rider = lazy(() => import('./pages/Rider'));
const Driver = lazy(() => import('./pages/Driver'));
const Control = lazy(() => import('./pages/Control'));
const Compare = lazy(() => import('./pages/Compare'));
const Learn = lazy(() => import('./pages/Learn'));
const Results = lazy(() => import('./pages/Results'));

function Splash() {
  return (
    <div className="grid min-h-dvh place-items-center bg-paper">
      <div className="flex animate-pulse flex-col items-center gap-3">
        <LogoMark size={44} />
        <span className="text-[13px] font-medium text-neutral-400">FairFare</span>
      </div>
    </div>
  );
}

function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center bg-paper px-6 text-center">
      <div>
        <LogoMark size={44} />
        <h1 className="mt-4 text-[28px] font-extrabold tracking-tight">Nothing here</h1>
        <p className="mt-1 text-neutral-500">This page does not exist.</p>
        <Link to="/" className="mt-5 inline-block rounded-full bg-neutral-950 px-5 py-2.5 text-[14px] font-semibold text-white">Go home</Link>
      </div>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Suspense fallback={<Splash />}>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/rider" element={<Rider />} />
        <Route path="/driver" element={<Driver />} />
        <Route path="/control" element={<Control />} />
        <Route path="/compare" element={<Compare />} />
        <Route path="/learn" element={<Learn />} />
        <Route path="/results" element={<Results />} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}

export default function App() {
  const [choice, setChoice] = useState(null);
  useEffect(() => {
    let alive = true;
    chooseBackend().then((c) => {
      if (!alive) return;
      if (c.mode === 'mock') window.__fairfareMock = c.backend; // demo mode only: lets you drive the fake city from the console
      setChoice(c);
    });
    return () => { alive = false; };
  }, []);
  if (!choice) return <Splash />;
  return (
    <BackendProvider backend={choice.backend} mode={choice.mode} reason={choice.reason}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </BackendProvider>
  );
}
