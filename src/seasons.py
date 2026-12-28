"""Keep genuinely separate intakes distinct, without weakening delivery history checks."""

from __future__ import annotations

from datetime import date

import intern_period
import public_posts


def intake(text, created, today):
    day = public_posts.posted(text)
    if not day:
        try:
            day = date.fromisoformat((created or "")[:10])
        except (TypeError, ValueError):
            day = today
    item = intern_period.analyse(text, today=today, published=day)
    if (
        item["kind"] not in {"spring", "summer", "winter", "autumn", "explicit"}
        or len(item["ranges"]) != 1
    ):
        return None
    block = item["ranges"][0]
    if not block["start"] or not block["end"]:
        return None
    return (
        item["kind"],
        date.fromisoformat(block["start"]),
        date.fromisoformat(block["end"]),
    )


def distinct(first, second, today):
    """Conservative distinction for the same employer / same email.

    A small adjustment to a report date does not establish a new intake.
    A deadline, a diploma year or a minimum duration never establishes one.
    """
    older = intake(first["raw"], first["created"], today)
    if not older:
        return False
    newer = intake(second, "", today)
    if not newer:
        return False
    gap = max(older[1] - newer[2], newer[1] - older[2]).days
    return gap >= 35 or (gap > 0 and older[0] != "explicit" and newer[0] != "explicit")
