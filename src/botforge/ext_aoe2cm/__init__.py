"""ext-aoe2cm — the aoe2cm preset provider (civ draft pools).

A pure utility provider: no Game contract, no realtime feed — the civ
draft pool generator over the community aoe2cm preset API
(``https://cm.aoe2.se`` beta / ``https://aoe2cm.net`` prod). The
callers hand the base preset URL (beta or prod rides the URL, never
the code) and read the drawn preset's link back. Consumed through the
provider seam only (R1: the adapter imports nothing beyond the shared
utils; R7: no mod opens a socket — this adapter is the door).
"""

from __future__ import annotations

from botforge.ext_aoe2cm.adapter import (
    Aoe2cmAdapter,
    Aoe2cmCreationRefused,
    Aoe2cmError,
    Aoe2cmPoolTooSmall,
    Aoe2cmPresetNotFound,
    Aoe2cmUnreachable,
    Aoe2cmUnsupportedShape,
)

PROVIDER_ID = "ext-aoe2cm"
