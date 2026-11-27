"""FairFare - a live ride-hailing demo built on the MTP research code.

Importing this package puts the research project root on ``sys.path`` so the
research package ``ltf`` is reused (read-only) instead of copied, and turns off
bytecode writing so nothing is ever written inside the research folder.
"""
from __future__ import annotations

import logging
import sys

sys.dont_write_bytecode = True

from .paths import RESEARCH_ROOT  # noqa: E402

if str(RESEARCH_ROOT) not in sys.path:
    sys.path.insert(0, str(RESEARCH_ROOT))

__version__ = "0.1.0"
APP_NAME = "FairFare"
TAGLINE = "Every hour counts"


def quiet_research_logs(level: int = logging.WARNING) -> None:
    """The research code logs every step at INFO; the app only wants warnings.

    ``ltf.utils`` sets its logger to INFO when first imported, so import it
    first and lower the level afterwards.
    """
    import ltf.utils  # noqa: F401

    logging.getLogger("ltf").setLevel(level)
