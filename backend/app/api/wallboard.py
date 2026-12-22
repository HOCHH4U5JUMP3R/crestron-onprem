"""Kennzahlen fuer die Wandanzeige: aktueller Stand und die laufende Woche."""
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import viewer
from ..config import settings
from ..db import get_db
from ..models import AlertEvent, AlertState, DeviceEvent, DeviceKind, DeviceStatus, Location, utcnow
from ..services import location_path, rooms, scopes, worst_status
from .overview import _aware, _intervals

router = APIRouter(prefix="/api", tags=["Wandanzeige"])

WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


def _alarm_periods(events: list[AlertEvent], open_since: dict[int, datetime], now: datetime):
    """Zeitraeume je Raum, in denen ein Alarm bestand: (room_id, Beginn, Ende oder None wenn offen)."""
    periods, started = [], {}
    for e in sorted(events, key=lambda x: (_aware(x.ts), x.id)):
        if e.kind == "raised":
            started[e.room_id] = _aware(e.ts)
        elif e.kind == "resolved" and e.room_id in started:
            periods.append((e.room_id, started.pop(e.room_id), _aware(e.ts)))
    for room_id, ts in started.items():
        if room_id in open_since:
            periods.append((room_id, ts, None))
    return periods


def _on_intervals(events: list[DeviceEvent], start: datetime, end: datetime) -> list[tuple[datetime, datetime]]:
    """Zeitraeume, in denen ein Meeting lief (Ereignisse nach Zeit sortiert), beschnitten auf [start, end]."""
    out, state, since = [], "off", start
    for e in events:
        ts = _aware(e.ts)
        if ts < start:
            state = e.value
            continue
        if ts > end:
            break
        if state == "on" and e.value != "on":
            out.append((since, ts))
        if e.value == "on" and state != "on":
            since = ts
        state = e.value
    if state == "on":
        out.append((max(since, start), end))
    return [(b, e) for b, e in out if e > b]


def _overlap(intervals, windows) -> float:
    return sum(max(0.0, (min(e, we) - max(b, wb)).total_seconds()) for b, e in intervals for wb, we in windows)


@router.get("/scopes", dependencies=[Depends(viewer)])
def list_scopes(db: Session = Depends(get_db)):
    """Auswahl fuer den Standortfilter (auch fuer die Wandanzeige ohne Anmeldung)."""
    return scopes(db)


@router.get("/wallboard", dependencies=[Depends(viewer)])
def wallboard(location: int | None = None, db: Session = Depends(get_db)):
    tz = ZoneInfo(settings.timezone)
    now = utcnow()
    local_now = now.astimezone(tz)
    today = local_now.date()
    week_start_local = datetime.combine(today - timedelta(days=today.weekday()), time.min, tz)
    week_start = week_start_local.astimezone(now.tzinfo)
    day_start = datetime.combine(today, time.min, tz).astimezone(now.tzinfo)

    room_list = [r for r in rooms(db, location) if r.devices]
    in_scope = {r.id for r in rooms(db, location)}
    states = {s.room_id: s for s in db.scalars(select(AlertState).where(AlertState.raised_at.is_not(None)))
              if s.room_id in in_scope}
    tiles = []
    for r in room_list:
        st = states.get(r.id)
        tiles.append({
            "id": r.id, "name": r.name, "path": location_path(r), "resource_name": r.resource_name or "", "status": worst_status(list(r.devices)).value,
            "in_meeting": any((d.details or {}).get("in_meeting") for d in r.devices),
            "alarm": None if st is None else ("acked" if st.ack_at else "open"),
            "problems": st.problems if st else [],
        })

    # Alarme dieser Woche (plus offene, die frueher begonnen haben)
    alert_events = [e for e in db.scalars(select(AlertEvent).where(AlertEvent.kind.in_(("raised", "resolved"))))
                    if e.room_id in in_scope]
    periods = _alarm_periods(alert_events, {k: v.raised_at for k, v in states.items()}, now)
    week_periods = [(rid, b, e) for rid, b, e in periods if (e or now) > week_start]
    resolved_week = [(b, e) for _, b, e in week_periods if e is not None and e >= week_start]
    resolved_today = [p for p in resolved_week if p[1] >= day_start]
    downtime = sum(((e or now) - max(b, week_start)).total_seconds() for _, b, e in week_periods)
    capacity = len(room_list) * max((now - week_start).total_seconds(), 1)
    availability = round(100 * (1 - downtime / capacity), 1) if room_list else None
    mttr = round(sum((e - b).total_seconds() for b, e in resolved_week) / len(resolved_week) / 60) if resolved_week else None

    # Meetings dieser Woche: Beginn-Ereignisse und Meetingzeit je Tag, aus den Teams-Rooms-PCs
    days = []
    for i in range(7):
        d_start = (week_start_local + timedelta(days=i)).astimezone(now.tzinfo)
        days.append({"day": WEEKDAYS[i], "date": (week_start_local + timedelta(days=i)).date().isoformat(),
                     "start": d_start, "end": d_start + timedelta(days=1),
                     "meetings": 0, "meeting_hours": 0.0, "alarms": 0, "future": d_start > now})
    # Arbeitszeitfenster dieser Woche bis jetzt (fuer die Auslastung)
    work = []
    for i, day in enumerate(days):
        if i + 1 not in settings.work_days:
            continue
        local_day = (week_start_local + timedelta(days=i)).date()
        wb = datetime.combine(local_day, time(settings.work_start), tz).astimezone(now.tzinfo)
        end_day, end_hour = (local_day + timedelta(days=1), 0) if settings.work_end >= 24 else (local_day, settings.work_end)
        we = min(datetime.combine(end_day, time(end_hour), tz).astimezone(now.tzinfo), now)
        if we > wb:
            work.append((wb, we))
    work_seconds = sum((we - wb).total_seconds() for wb, we in work)

    meeting_seconds_week = 0.0
    meetings_week = 0
    work_meeting_seconds = 0.0
    per_room = []
    for room in room_list:
        r_seconds, r_work, r_count = 0.0, 0.0, 0
        for pc in [d for d in room.devices if d.kind == DeviceKind.mtr_pc]:
            usage = list(db.scalars(select(DeviceEvent).where(
                DeviceEvent.device_id == pc.id, DeviceEvent.type == "usage",
                DeviceEvent.key == "in_meeting").order_by(DeviceEvent.ts)))
            iv = _on_intervals(usage, week_start, now)
            r_seconds += sum((e - b).total_seconds() for b, e in iv)
            r_work += _overlap(iv, work)
            r_count += sum(1 for e in usage if e.value == "on" and _aware(e.ts) >= week_start)
            _per_day(usage, days, now)
        meeting_seconds_week += r_seconds
        work_meeting_seconds += r_work
        meetings_week += r_count
        if r_count or r_seconds:
            per_room.append({"id": room.id, "name": room.name, "path": location_path(room), "meetings": r_count,
                             "meeting_hours": round(r_seconds / 3600, 1),
                             "utilization": round(100 * r_work / work_seconds, 1) if work_seconds else None})
    per_room.sort(key=lambda x: (-x["meeting_hours"], -x["meetings"], x["name"]))
    utilization = round(100 * work_meeting_seconds / (work_seconds * len(room_list)), 1) \
        if work_seconds and room_list else None

    for e in alert_events:
        if e.kind == "raised":
            for day in days:
                if day["start"] <= _aware(e.ts) < day["end"]:
                    day["alarms"] += 1

    scope = db.get(Location, location) if location is not None else None
    return {
        "now": now,
        "scope": None if scope is None else {"id": scope.id, "name": scope.name, "path": location_path(scope)},
        "rooms_total": len(room_list),
        "rooms_in_meeting": sum(1 for t in tiles if t["in_meeting"]),
        "rooms_with_alarm": len(states),
        "alarms_unacked": sum(1 for s in states.values() if s.ack_at is None),
        "rooms_with_warning": sum(1 for t in tiles if t["status"] in (DeviceStatus.warning.value, DeviceStatus.offline.value)),
        "resolved_today": len(resolved_today),
        "resolved_week": len(resolved_week),
        "availability_week": availability,
        "mttr_week_minutes": mttr,
        "meetings_week": meetings_week,
        "meeting_hours_week": round(meeting_seconds_week / 3600, 1),
        "utilization_week": utilization,
        "work_hours": f"{settings.work_start}–{settings.work_end} Uhr",
        "top_rooms": per_room[:5],
        "days": [{k: (round(v, 1) if k == "meeting_hours" else v) for k, v in d.items() if k not in ("start", "end")}
                 for d in days],
        "rooms": tiles,
    }


def _per_day(usage: list[DeviceEvent], days: list[dict], now: datetime) -> None:
    for day in days:
        if day["future"]:
            continue
        end = min(day["end"], now)
        day["meeting_hours"] += _intervals(usage, day["start"], end, "off", {"on"}) / 3600
        day["meetings"] += sum(1 for e in usage if e.value == "on" and day["start"] <= _aware(e.ts) < end)
