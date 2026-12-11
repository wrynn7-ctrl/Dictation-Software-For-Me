"""Which edition of the app this is.

"standalone": everything happens on this computer; there is no server code in
the program at all. "networked": can also use a dictation server.

The installers decide by leaving the server module out of the standalone
build. From source both are present, so it is the networked edition unless
the DICTATION_EDITION environment variable says "standalone".
"""
from __future__ import annotations

import importlib.util
import os

NETWORKED = (
    os.environ.get("DICTATION_EDITION", "").lower() != "standalone"
    and importlib.util.find_spec("dictation.remote") is not None
)
NAME = "networked" if NETWORKED else "standalone"
