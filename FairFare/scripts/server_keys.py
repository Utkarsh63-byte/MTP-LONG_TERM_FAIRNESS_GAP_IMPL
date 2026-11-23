"""Write frontend/src/test/fixtures/server_keys.json from the backend's own key sets.

The frontend's contract test (src/api/contract.test.jsx) compares its key lists
with this file, so the two sides cannot drift apart. The key sets come from the
backend tests (tests/test_live.py, tests/test_api.py), fairfare/geocode.py,
fairfare/api/app.py and one suggestions answer of the tiny test city.

Run from FairFare/backend:
    PYTHONDONTWRITEBYTECODE=1 ../.venv/bin/python ../scripts/server_keys.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
OUT = BACKEND.parent / "frontend" / "src" / "test" / "fixtures" / "server_keys.json"
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]
sys.dont_write_bytecode = True


def suggestion_keys() -> list[str]:
    from fairfare.engine.live import LiveEngine
    from fairfare.sim import adapter as A
    from fairfare.testing import make_tiny_bundle

    with tempfile.TemporaryDirectory() as tmp:
        path = make_tiny_bundle(Path(tmp) / "tiny")
        rt = A.load_runtime("tiny", bundle_path=path, models_dir=Path(tmp) / "models")
        eng = LiveEngine(rt, "greedy_eff")
        row = rt.bundle.nodes.iloc[0]
        rows = eng.suggestions(float(row.lat), float(row.lon))
        if not rows:
            raise SystemExit("the tiny city gave no suggestions")
        return sorted(rows[0])


def main() -> int:
    import test_api as TA
    import test_live as TL
    import test_live_reposition as TR

    from fairfare import geocode, quiet_research_logs
    from fairfare.api import app as APP

    quiet_research_logs()
    shapes = {
        "Algorithm": TA.ALGO_KEYS, "Candidate": TL.CANDIDATE_KEYS,
        "CompareFramePart": APP.FRAME_KEYS, "Counterfactual": TL.COUNTER_KEYS,
        "Decision": TL.DECISION_KEYS, "DriverCard": TL.CARD_KEYS,
        "DriverSummary": TL.DRIVER_SUMMARY_KEYS, "Event": TL.EVENT_KEYS,
        "Metrics": TL.METRICS_KEYS, "Offer": TL.OFFER_KEYS, "Persona": TL.PERSONA_KEYS,
        "PersonaFleet": TL.FLEET_KEYS, "PersonaToday": TL.TODAY_KEYS,
        "PersonaWeek": TL.WEEK_KEYS, "Quote": TL.QUOTE_KEYS, "RecentTrip": TL.RECENT_KEYS,
        "ResultRow": APP.ROW_KEYS, "Ride": TL.RIDE_KEYS, "SearchResult": geocode.RESULT_KEYS,
        "Session": TL.SESSION_KEYS, "Story": TL.STORY_KEYS,
        "StoryDriver": TL.STORY_DRIVER_KEYS, "Suggestion": suggestion_keys(),
        "WsTick": TL.TICK_KEYS, "RepositionInfo": TR.REPO_SESSION_KEYS,
        "RepositionStats": TR.REPO_STATS_KEYS, "RepositionDecision": TR.REPO_DECISION_KEYS,
        "RepositionOption": TR.REPO_OPTION_KEYS, "PersonaReposition": TR.PERSONA_REPO_KEYS,
        "RepositionView": {"mode", "trained", "model", "stats", "decisions"},
    }
    doc = {"source": "scripts/server_keys.py: backend/tests/test_live.py, test_live_reposition.py, tests/test_api.py, "
                     "fairfare/geocode.py, fairfare/api/app.py and the tiny city's suggestions",
           "shapes": {k: sorted(v) for k, v in sorted(shapes.items())}}
    OUT.write_text(json.dumps(doc, indent=1) + "\n")
    print(f"wrote {OUT.relative_to(BACKEND.parent)} ({len(shapes)} shapes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
