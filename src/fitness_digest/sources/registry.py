"""Source registry: maps SourceName enum values to source implementation classes.

The TOML registry (pyproject.toml [tool.fitness-digest.sources.*]) holds
configuration (feed URL, display name, env toggle). This module holds the
*class* registry — which Python class handles each source.

For RSS/Atom sources, no entry is needed here: the factory defaults to RSSSource.
Non-RSS sources (e.g. JSON APIs) must add an entry mapping their SourceName to
a custom Source subclass.

Adding a new RSS source therefore only requires:
  1. A new SourceName enum value
  2. A new TOML config block
  3. (no changes here)

Adding a new non-RSS source additionally requires:
  4. A new Source subclass
  5. An entry in SOURCE_CLASS_REGISTRY below
"""

from __future__ import annotations

from fitness_digest.enums import SourceName
from fitness_digest.sources.base import Source
from fitness_digest.sources.harvard_health import HarvardHealthSource

# Maps SourceName → custom Source subclass. RSSSource is the default when absent.
SOURCE_CLASS_REGISTRY: dict[SourceName, type[Source]] = {
    SourceName.HARVARD_HEALTH: HarvardHealthSource,
}
