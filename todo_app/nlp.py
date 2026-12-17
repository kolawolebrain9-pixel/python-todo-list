"""Natural-language quick-capture parser for Paperline (Todoist-style input)."""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta
from typing import Any

WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thur": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}

MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

PRIORITY_ALIASES = {
    "urgent": "urgent", "p1": "urgent", "critical": "urgent",
    "high": "high", "p2": "high",
    "medium": "medium", "med": "medium", "p3": "medium",
    "low": "low", "p4": "low",
}

RECURRENCE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("daily", re.compile(r"\b(?:every\s+day|daily|each\s+day)\b", re.IGNORECASE)),
    ("weekly", re.compile(r"\b(?:every\s+week|weekly|each\s+week)\b", re.IGNORECASE)),
    ("monthly", re.compile(r"\b(?:every\s+month|monthly|each\s+month)\b", re.IGNORECASE)),
]


def _add_months(dt: datetime, months: int) -> datetime:
    month_idx = dt.month - 1 + months
    year = dt.year + month_idx // 12
    month = (month_idx % 12) + 1
    day = min(dt.day, calendar.monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def _next_weekday(ref: datetime, target_wd: int, force_next_week: bool = False) -> datetime:
    days_ahead = (target_wd - ref.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    elif force_next_week and target_wd > ref.weekday():
        days_ahead += 7
    return ref + timedelta(days=days_ahead)


def _strip_span(text: str, start: int, end: int) -> str:
    return (text[:start] + " " + text[end:]).strip()


def parse_quick_input(raw: str, now: datetime | None = None) -> dict[str, Any]:
    """Parse a natural-language task string into structured fields and clean title.

    Supports:
      - #tags (e.g. #work, #health)
      - @Category (e.g. @Work, @Personal)
      - Priorities: !urgent, !high, !medium, !low, p1, p2, p3, p4
      - Recurrence: daily / every day, weekly / every week, monthly / every month
      - Dates: today, tomorrow, tmr, next week, weekdays (mon..sun, next friday),
               in N days/weeks, YYYY-MM-DD, Mon DD / DD Mon
      - Times: 5pm, 5:30pm, 14:00, morning, afternoon, evening, noon, midnight
    """
    ref = (now or datetime.now()).replace(second=0, microsecond=0)
    working = f" {raw.strip()} "
    tokens: list[dict[str, str]] = []

    # 1. Tags (#tag)
    tags: list[str] = []
    seen_tags: set[str] = set()

    def _tag_repl(m: re.Match[str]) -> str:
        t = m.group(1).lower()
        if t not in seen_tags:
            seen_tags.add(t)
            tags.append(t)
            tokens.append({"kind": "tag", "label": f"#{t}", "raw": m.group(0)})
        return " "

    working = re.sub(r"(?<!\w)#([A-Za-z0-9_-]{1,32})", _tag_repl, working)

    # 2. Category (@Category)
    category: str | None = None

    def _cat_repl(m: re.Match[str]) -> str:
        nonlocal category
        if category is None:
            category = m.group(1).strip().title()
            tokens.append({"kind": "category", "label": category, "raw": m.group(0)})
        return " "

    working = re.sub(r"(?<!\w)@([A-Za-z][A-Za-z0-9_-]{0,31})", _cat_repl, working)

    # 3. Priority (!high, !urgent, p1..p4)
    priority: str | None = None
    prio_pat = re.compile(r"(?<!\w)(?:!(urgent|high|medium|med|low)|\b(p[1-4]))\b", re.IGNORECASE)
    m_prio = prio_pat.search(working)
    if m_prio:
        raw_p = (m_prio.group(1) or m_prio.group(2)).lower()
        priority = PRIORITY_ALIASES[raw_p]
        tokens.append({"kind": "priority", "label": priority.title(), "raw": m_prio.group(0).strip()})
        working = _strip_span(working, m_prio.start(), m_prio.end())

    # 4. Recurrence (prefer explicit "every ..." or trailing keyword so "Weekly team sync" stays intact)
    recurrence = "none"
    for rec_val, rec_pat in RECURRENCE_PATTERNS:
        matches = list(rec_pat.finditer(working))
        if matches:
            m_rec = matches[-1]
            recurrence = rec_val
            tokens.append({"kind": "recurrence", "label": rec_val.title(), "raw": m_rec.group(0)})
            working = _strip_span(working, m_rec.start(), m_rec.end())
            break

    # 5. Dates
    parsed_date: datetime | None = None

    # 5a. ISO YYYY-MM-DD
    m_iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", working)
    if m_iso:
        try:
            parsed_date = datetime.strptime(m_iso.group(1), "%Y-%m-%d")
            tokens.append({"kind": "date", "label": m_iso.group(1), "raw": m_iso.group(1)})
            working = _strip_span(working, m_iso.start(), m_iso.end())
        except ValueError:
            parsed_date = None

    # 5b. "in N days/weeks/months"
    if parsed_date is None:
        m_rel = re.search(r"\bin\s+(\d+)\s+(day|days|week|weeks|month|months)\b", working, re.IGNORECASE)
        if m_rel:
            qty = int(m_rel.group(1))
            unit = m_rel.group(2).lower()
            if unit.startswith("day"):
                parsed_date = ref + timedelta(days=qty)
            elif unit.startswith("week"):
                parsed_date = ref + timedelta(weeks=qty)
            else:
                parsed_date = _add_months(ref, qty)
            tokens.append({"kind": "date", "label": parsed_date.strftime("%b %d"), "raw": m_rel.group(0)})
            working = _strip_span(working, m_rel.start(), m_rel.end())

    # 5c. "today" / "tomorrow" / "tmr" / "next week"
    if parsed_date is None:
        m_kw = re.search(r"\b(today|tod|tomorrow|tmr|tmrw|next\s+week)\b", working, re.IGNORECASE)
        if m_kw:
            kw = m_kw.group(1).lower()
            if kw in ("today", "tod"):
                parsed_date = ref
                lbl = "Today"
            elif kw.startswith("next"):
                parsed_date = ref + timedelta(days=(7 - ref.weekday()) % 7 or 7)
                lbl = "Next week"
            else:
                parsed_date = ref + timedelta(days=1)
                lbl = "Tomorrow"
            tokens.append({"kind": "date", "label": lbl, "raw": m_kw.group(0)})
            working = _strip_span(working, m_kw.start(), m_kw.end())

    # 5d. Weekday names: "next friday", "on monday", "fri"
    if parsed_date is None:
        wd_names = "|".join(sorted(WEEKDAYS.keys(), key=len, reverse=True))
        m_wd = re.search(rf"\b(?:(next|this|on)\s+)?({wd_names})\b", working, re.IGNORECASE)
        if m_wd:
            prefix = (m_wd.group(1) or "").lower()
            wd_str = m_wd.group(2).lower()
            parsed_date = _next_weekday(ref, WEEKDAYS[wd_str], force_next_week=(prefix == "next"))
            tokens.append({"kind": "date", "label": parsed_date.strftime("%a %b %d"), "raw": m_wd.group(0).strip()})
            working = _strip_span(working, m_wd.start(), m_wd.end())

    # 5e. Month + Day: "Dec 25" or "25 Dec"
    if parsed_date is None:
        mon_names = "|".join(sorted(MONTHS.keys(), key=len, reverse=True))
        m_md = re.search(rf"\b({mon_names})\s+(\d{{1,2}})\b|\b(\d{{1,2}})\s+({mon_names})\b", working, re.IGNORECASE)
        if m_md:
            if m_md.group(1):
                mon = MONTHS[m_md.group(1).lower()]
                day = int(m_md.group(2))
            else:
                day = int(m_md.group(3))
                mon = MONTHS[m_md.group(4).lower()]
            year = ref.year
            try:
                cand = datetime(year, mon, day)
                if cand.date() < ref.date():
                    cand = datetime(year + 1, mon, day)
                parsed_date = cand
                tokens.append({"kind": "date", "label": cand.strftime("%b %d"), "raw": m_md.group(0)})
                working = _strip_span(working, m_md.start(), m_md.end())
            except ValueError:
                pass

    # 6. Time: "at 5pm", "5:30 pm", "14:00", "morning", "evening", "noon"
    parsed_hm: tuple[int, int] | None = None
    m_time = re.search(
        r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\b(?:at\s+)?([01]?\d|2[0-3]):([0-5]\d)\b",
        working,
        re.IGNORECASE,
    )
    if m_time:
        if m_time.group(3):
            hour = int(m_time.group(1))
            minute = int(m_time.group(2) or 0)
            mer = m_time.group(3).lower()
            if 1 <= hour <= 12 and 0 <= minute <= 59:
                if mer == "pm" and hour != 12:
                    hour += 12
                elif mer == "am" and hour == 12:
                    hour = 0
                parsed_hm = (hour, minute)
        else:
            hour = int(m_time.group(4))
            minute = int(m_time.group(5))
            parsed_hm = (hour, minute)
        if parsed_hm is not None:
            tokens.append({"kind": "time", "label": f"{parsed_hm[0]:02d}:{parsed_hm[1]:02d}", "raw": m_time.group(0).strip()})
            working = _strip_span(working, m_time.start(), m_time.end())
    else:
        m_part = re.search(r"\b(?:this\s+|in\s+the\s+)?(morning|afternoon|evening|tonight|noon|midnight)\b", working, re.IGNORECASE)
        if m_part:
            part = m_part.group(1).lower()
            part_map = {
                "morning": (9, 0),
                "noon": (12, 0),
                "afternoon": (14, 0),
                "evening": (18, 0),
                "tonight": (20, 0),
                "midnight": (23, 59),
            }
            parsed_hm = part_map[part]
            if parsed_date is None and part in ("tonight", "evening", "afternoon", "morning"):
                parsed_date = ref
                tokens.append({"kind": "date", "label": "Today", "raw": part})
            tokens.append({"kind": "time", "label": f"{parsed_hm[0]:02d}:{parsed_hm[1]:02d}", "raw": m_part.group(0).strip()})
            working = _strip_span(working, m_part.start(), m_part.end())

    due_date: str | None = None
    if parsed_date is not None or parsed_hm is not None:
        base_dt = parsed_date or ref
        hour, minute = parsed_hm if parsed_hm is not None else (17, 0)
        final_dt = base_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if parsed_date is None and parsed_hm is not None and final_dt < ref:
            final_dt += timedelta(days=1)
        due_date = final_dt.strftime("%Y-%m-%dT%H:%M")

    # Clean dangling connectors ("at", "on", "by") only when left right at end
    clean_title = " ".join(working.split()).strip(" ,-")
    clean_title = re.sub(r"\s+\b(?:at|on|by|for)$", "", clean_title, flags=re.IGNORECASE).strip()

    return {
        "title": clean_title or raw.strip(),
        "due_date": due_date,
        "priority": priority or "medium",
        "category": category or "General",
        "tags": tags,
        "recurrence": recurrence,
        "tokens": tokens,
    }
