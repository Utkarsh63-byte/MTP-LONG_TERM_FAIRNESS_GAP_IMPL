"""Filesystem layout. Everything FairFare writes lives under ``FairFare/data``."""
from __future__ import annotations

from pathlib import Path

PACKAGE = Path(__file__).resolve().parent          # FairFare/backend/fairfare
BACKEND = PACKAGE.parent                           # FairFare/backend
APP_ROOT = BACKEND.parent                          # FairFare
RESEARCH_ROOT = APP_ROOT.parent                    # the MTP research project (read-only)

DATA = APP_ROOT / "data"
RAW = DATA / "raw"
BUNDLES = DATA / "bundles"
MODELS = DATA / "models"
RESULTS = DATA / "results"
FRONTEND_DIST = APP_ROOT / "frontend" / "dist"

CITY_IDS = ["nyc", "chicago", "bengaluru"]


def bundle_dir(city_id: str) -> Path:
    return BUNDLES / city_id


def models_dir(city_id: str) -> Path:
    return MODELS / city_id


def results_dir(city_id: str) -> Path:
    return RESULTS / city_id


def raw_dir(city_id: str) -> Path:
    return RAW / city_id
