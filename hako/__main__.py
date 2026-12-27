import sys
import time

_t0 = time.monotonic()
# The GUI shows the first progress event as soon as it lands: write it before importing anything
_early = sys.argv[1:2] == ["capture"] and "--json" in sys.argv[2:]
if _early:
    import os

    if os.environ.get("HAKO_PROGRESS", "1") != "0":
        sys.stderr.write('{"event":"progress","phase":"start","detail":"capture","elapsed":0.0}\n')
        sys.stderr.flush()

from .cli import main  # noqa: E402

raise SystemExit(main(t0=_t0, announced=_early))
