import hashlib
import json
import re
import uuid
from datetime import date as date_cls, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import IntegrityError, transaction

from django.utils import timezone
from django.http import HttpResponse, JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.views.decorators.csrf import csrf_exempt

from .models import Court, Facility, Hold, HoldItem, OpenPlaySession, RetryRecord

OPENING_HOUR = 8   # 8:00 AM
CLOSING_HOUR = 24  # midnight


def error_response(status, code, message, field_errors=None):
    body = {"error": {"code": code, "message": message}}
    if field_errors:
        body["error"]["fieldErrors"] = field_errors
    return JsonResponse(body, status=status)


def read_filters(request):
    """Check facilityId, sport and date. Returns (facility, sport, day, tz, error).

    If error is not None, return it straight away as the response."""
    facility_id = request.GET.get("facilityId", "").strip()
    sport = request.GET.get("sport", "").strip()
    date_text = request.GET.get("date", "").strip()

    problems = {}
    if not facility_id:
        problems["facilityId"] = "facilityId is required."
    if sport not in dict(Court.SPORTS):
        problems["sport"] = "Choose pickleball or basketball."
    day = None
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date_text):
            raise ValueError
        day = date_cls.fromisoformat(date_text)
    except ValueError:
        problems["date"] = "Use a real date like 2030-01-01."
    if problems:
        return None, None, None, None, error_response(
            422, "INVALID_FIELDS", "Check the highlighted fields.", problems
        )

    try:
        facility = Facility.objects.get(pk=facility_id)
    except Facility.DoesNotExist:
        return None, None, None, None, error_response(
            404, "NOT_FOUND", "That facility does not exist."
        )

    return facility, sport, day, ZoneInfo(facility.time_zone), None


def find_tariff(tariffs, hour, slot_start):
    """Return the rate that applies to this hour, or None."""
    matches = [
        t for t in tariffs
        if t.start_hour <= hour < t.end_hour
        and t.effective_from <= slot_start
        and (t.effective_to is None or slot_start < t.effective_to)
    ]
    if not matches:
        return None
    return max(matches, key=lambda t: t.effective_from)


@require_GET
def availability(request):
    facility, sport, day, tz, error = read_filters(request)
    if error:
        return error

    now = timezone.now()
    owner = guest_hash(request)
    day_start = datetime.combine(day, time(0), tzinfo=tz)
    day_end = day_start + timedelta(days=1)

    # Which hours are currently held, and by whom (expired holds don't count).
    held = {}
    for court_id, start_at, holder in HoldItem.objects.filter(
        active=True,
        hold__state="active",
        hold__expires_at__gt=now,
        court__facility=facility,
        court__sport=sport,
        start_at__gte=day_start,
        start_at__lt=day_end,
    ).values_list("court_id", "start_at", "hold__recovery_hash"):
        held[(court_id, start_at.astimezone(tz).hour)] = holder

    # NEW: time taken by Open Play sessions. A court hosting a session can't be booked.
    open_play_blocks = {}
    for court_id, starts, ends in OpenPlaySession.objects.filter(
        court__facility=facility,
        court__sport=sport,
        status="active",
        starts__lt=day_end,
        ends__gt=day_start,
    ).values_list("court_id", "starts", "ends"):
        open_play_blocks.setdefault(court_id, []).append((starts, ends))

    courts = []
    for court in facility.courts.filter(active=True, sport=sport).order_by("id"):
        tariffs = list(court.tariffs.all())
        slots = []
        for hour in range(OPENING_HOUR, CLOSING_HOUR):
            start = datetime.combine(day, time(hour), tzinfo=tz)
            end = start + timedelta(hours=1)
            # Closed hours are still listed (the frontend needs all 16)
            # but get no rate, so they can't be chosen.
            is_open = facility.opens_at <= hour < facility.closes_at
            tariff = find_tariff(tariffs, hour, start) if is_open else None
            slot = {
                "id": f"{day.isoformat()}_{court.id}_{hour}",
                "courtId": court.id,
                "startAt": start.isoformat(),
                "endAt": end.isoformat(),
                # No rate set for this hour means it can't be sold yet.
                "status": "available" if tariff else "booked",
                "priceBand": tariff.price_band if tariff else "off-peak",
                "amount": tariff.amount if tariff else 0,
            }
            # NEW: an overlapping Open Play session makes the hour unavailable.
            taken_by_open_play = any(
                s < end and e > start for s, e in open_play_blocks.get(court.id, [])
            )
            if taken_by_open_play:
                slot["status"] = "booked"
            else:
                holder = held.get((court.id, hour))
                if holder is not None:
                    slot["status"] = "held"
                    slot["heldByYou"] = owner is not None and holder == owner
            slots.append(slot)
        courts.append({
            "id": court.id,
            "name": court.name,
            "kind": court.kind,
            "slots": slots,
        })

    return JsonResponse({
        "facilityId": facility.id,
        "sport": sport,
        "date": day.isoformat(),
        "serverNow": timezone.now().astimezone(tz).isoformat(timespec="seconds"),
        "courts": courts,
    })

@require_GET
def open_play(request):
    facility, sport, day, tz, error = read_filters(request)
    if error:
        return error

    # The selected day, from midnight to midnight in the facility's time zone.
    day_start = datetime.combine(day, time(0), tzinfo=tz)
    day_end = day_start + timedelta(days=1)

    sessions = list(
        OpenPlaySession.objects
        .filter(
            court__facility=facility,
            court__sport=sport,
            status="active",              # canceled sessions are hidden
            starts__gte=day_start,
            starts__lt=day_end,
        )
        .select_related("court")
        .order_by("starts")
    )

    # NEW: count the seats currently held in each session (expired holds don't count).
    now = timezone.now()
    owner = guest_hash(request)
    held_count, mine = {}, set()
    for session_id, holder in HoldItem.objects.filter(
        active=True,
        hold__state="active",
        hold__expires_at__gt=now,
        session__in=sessions,
    ).values_list("session_id", "hold__recovery_hash"):
        held_count[session_id] = held_count.get(session_id, 0) + 1
        if owner is not None and holder == owner:
            mine.add(session_id)

    return JsonResponse({
        "facilityId": facility.id,
        "sport": sport,
        "date": day.isoformat(),
        "serverNow": timezone.now().astimezone(tz).isoformat(timespec="seconds"),
        "sessions": [
            {
                "id": str(s.id),
                "name": s.name,
                "courtId": s.court_id,
                "courtName": s.court.name,
                "startAt": s.starts.astimezone(tz).isoformat(),
                "endAt": s.ends.astimezone(tz).isoformat(),
                # No bookings exist yet, so nobody is registered.
                "registeredCount": 0,
                "heldCount": held_count.get(s.id, 0),
                "heldByYou": s.id in mine,      
                "capacity": s.capacity,
                "priceBand": s.price_band,
                "amount": s.amount,
            }
            for s in sessions
        ],
    })

HOLD_MINUTES = 10
MAX_HOURS_PER_HOLD = 16


def hash_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

def guest_hash(request):
    """Hash of the guest's X-Guest-Recovery header, or None if they didn't send one."""
    credential = request.headers.get("X-Guest-Recovery", "").strip()
    return hash_text(credential) if 16 <= len(credential) <= 200 else None

def parse_day(text):
    """Turn 'YYYY-MM-DD' into a date, or None if it isn't a real date."""
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date_cls.fromisoformat(text)
    except ValueError:
        return None


def expire_old_holds(now):
    """Free the hours and seats of holds whose 10 minutes have run out."""
    stale = Hold.objects.filter(state="active", expires_at__lte=now)
    HoldItem.objects.filter(hold__in=stale, active=True).update(active=False)
    stale.update(state="expired")


def serialize_hold(hold):
    """Turn a Hold into the JSON shape the frontend expects."""
    tz = ZoneInfo(hold.facility.time_zone)
    slots, quote_items, session_data = [], [], None

    for item in hold.items.select_related("court", "session__court"):
        if item.session_id:
            s = item.session
            session_data = {
                "id": str(s.id),
                "name": s.name,
                "courtId": s.court_id,
                "courtName": s.court.name,
                "startAt": s.starts.astimezone(tz).isoformat(),
                "endAt": s.ends.astimezone(tz).isoformat(),
                "registeredCount": 0,   # no bookings exist yet
                "capacity": s.capacity,
                "priceBand": s.price_band,
            }
            quote_items.append({"id": str(s.id), "amount": item.amount})
        else:
            start = item.start_at.astimezone(tz)
            slot_id = f"{start.date().isoformat()}_{item.court_id}_{start.hour}"
            slots.append({
                "id": slot_id,
                "courtId": item.court_id,
                "startAt": start.isoformat(),
                "endAt": (start + timedelta(hours=1)).isoformat(),
                "priceBand": item.price_band,
            })
            quote_items.append({"id": slot_id, "amount": item.amount})

    return {
        "id": str(hold.id),
        "context": {
            "facilityId": hold.facility_id,
            "sport": hold.sport,
            "date": hold.date.isoformat(),
            "mode": hold.mode,
        },
        "revision": hold.revision,
        "expiresAt": hold.expires_at.astimezone(tz).isoformat(timespec="seconds"),
        "serverNow": timezone.now().astimezone(tz).isoformat(timespec="seconds"),
        "slots": slots,
        "session": session_data,
        "quote": {
            "currency": hold.currency,
            "items": quote_items,
            "totalAmount": sum(i["amount"] for i in quote_items),
        },
    }


def plan_court_items(facility, sport, day, slot_ids, tz, now):
    """Check the requested hours. Returns (items, None) or (None, (status, code, message))."""
    invalid = (422, "INVALID_SELECTION")
    parsed = []
    for slot_id in slot_ids:
        try:
            date_part, rest = slot_id.split("_", 1)
            court_id, hour_text = rest.rsplit("_", 1)
            hour = int(hour_text)
            if str(hour) != hour_text:
                raise ValueError
        except ValueError:
            return None, (*invalid, "One of the selected hours is not valid.")
        if date_part != day.isoformat():
            return None, (*invalid, "Every hour must be on the selected date.")
        parsed.append((court_id, hour))

    if len({court_id for court_id, _ in parsed}) != 1:
        return None, (*invalid, "All hours must be on the same court.")
    hours = sorted(hour for _, hour in parsed)
    if hours != list(range(hours[0], hours[0] + len(hours))):
        return None, (*invalid, "The hours must be consecutive.")

    court = facility.courts.filter(pk=parsed[0][0], sport=sport, active=True).first()
    if court is None:
        return None, (*invalid, "That court is not available.")

    tariffs = list(court.tariffs.all())
    items = []
    for hour in hours:
        if not facility.opens_at <= hour < facility.closes_at:
            return None, (*invalid, "That hour is outside opening hours.")
        start = datetime.combine(day, time(hour), tzinfo=tz)
        end = start + timedelta(hours=1)
        if start <= now:
            return None, (*invalid, "That hour has already started.")
        # NEW: a court hosting an Open Play session can't be booked.
        if OpenPlaySession.objects.filter(
            court=court, status="active", starts__lt=end, ends__gt=start
        ).exists():
            return None, (409, "CONFLICT", "That hour is reserved for an Open Play session.")
        tariff = find_tariff(tariffs, hour, start)
        if tariff is None:
            return None, (*invalid, "That hour has no rate set yet.")
        items.append({
            "court": court,
            "start_at": start,
            "price_band": tariff.price_band,
            "amount": tariff.amount,
        })
    return items, None


def plan_open_play_item(facility, sport, day, session_id, tz, now):
    """Check the requested Open Play seat. Same return shape as plan_court_items."""
    invalid = (422, "INVALID_SELECTION")
    try:
        session_uuid = uuid.UUID(session_id)
    except ValueError:
        return None, (*invalid, "That session is not valid.")

    # Lock this session's row so two guests can't both take the last seat.
    session = (
        OpenPlaySession.objects.select_for_update(of=("self",))
        .select_related("court")
        .filter(pk=session_uuid)
        .first()
    )
    if (
        session is None
        or session.status != "active"
        or session.court.facility_id != facility.id
        or session.court.sport != sport
    ):
        return None, (*invalid, "That session is not available.")
    if session.starts.astimezone(tz).date() != day:
        return None, (*invalid, "That session is not on the selected date.")
    if session.starts <= now:
        return None, (*invalid, "That session has already started.")

    held = HoldItem.objects.filter(session=session, active=True).count()
    registered = 0   # no bookings exist yet
    if held + registered >= session.capacity:
        return None, (409, "CONFLICT", "That session is full.")

    return [{"session": session, "price_band": session.price_band, "amount": session.amount}], None


@csrf_exempt
@require_POST
def create_hold(request):
    credential = request.headers.get("X-Guest-Recovery", "").strip()
    key = request.headers.get("Idempotency-Key", "").strip()
    problems = {}
    if not 16 <= len(credential) <= 200:
        problems["recoveryCredential"] = "A valid X-Guest-Recovery header is required."
    if not 1 <= len(key) <= 200:
        problems["idempotencyKey"] = "An Idempotency-Key header is required."

    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return error_response(422, "INVALID_FIELDS", "The request body must be JSON.")

    facility_id = data.get("facilityId")
    sport = data.get("sport")
    mode = data.get("mode")
    day = parse_day(data.get("date"))
    slot_ids = data.get("slotIds")
    session_id = data.get("sessionId")

    if not isinstance(facility_id, str) or not facility_id.strip():
        problems["facilityId"] = "facilityId is required."
    if not isinstance(sport, str) or sport not in dict(Court.SPORTS):
        problems["sport"] = "Choose pickleball or basketball."
    if not isinstance(mode, str) or mode not in ("court", "open-play"):
        problems["mode"] = "Choose court or open-play."
    if day is None:
        problems["date"] = "Use a real date like 2030-01-01."
    if mode == "court":
        if (
            not isinstance(slot_ids, list)
            or not 1 <= len(slot_ids) <= MAX_HOURS_PER_HOLD
            or not all(isinstance(s, str) for s in slot_ids)
            or len(set(slot_ids)) != len(slot_ids)
        ):
            problems["slotIds"] = "Choose between 1 and 16 different hours."
    elif mode == "open-play":
        if not isinstance(session_id, str) or not session_id.strip():
            problems["sessionId"] = "sessionId is required."
    if problems:
        return error_response(422, "INVALID_FIELDS", "Check the highlighted fields.", problems)

    facility = Facility.objects.filter(pk=facility_id.strip()).first()
    if facility is None:
        return error_response(404, "NOT_FOUND", "That facility does not exist.")
    tz = ZoneInfo(facility.time_zone)
    now = timezone.now()

    # A retry with the same key must give the same answer, not a second hold.
    owner = hash_text(credential)
    fingerprint = hash_text(json.dumps({
        "facility": facility.id, "sport": sport, "date": day.isoformat(), "mode": mode,
        "slots": sorted(slot_ids) if mode == "court" else None,
        "session": session_id if mode == "open-play" else None,
    }, sort_keys=True))
    earlier = (
        RetryRecord.objects.filter(owner_hash=owner, operation="create_hold", key=key)
        .select_related("hold__facility")
        .first()
    )
    if earlier:
        if earlier.request_fingerprint != fingerprint:
            return error_response(
                422, "IDEMPOTENCY_KEY_REUSED", "That Idempotency-Key was used for a different request."
            )
        if earlier.hold.state != "active" or earlier.hold.expires_at <= now:
            return error_response(410, "HOLD_EXPIRED", "This hold is no longer active.")
        return JsonResponse(serialize_hold(earlier.hold), status=200)

    try:
        with transaction.atomic():
            expire_old_holds(now)
            if mode == "court":
                items, problem = plan_court_items(facility, sport, day, slot_ids, tz, now)
            else:
                items, problem = plan_open_play_item(facility, sport, day, session_id.strip(), tz, now)
            if problem:
                status, code, message = problem
                return error_response(status, code, message)

            hold = Hold.objects.create(
                facility=facility, sport=sport, date=day, mode=mode, recovery_hash=owner,
                expires_at=now + timedelta(minutes=HOLD_MINUTES),
            )
            for item in items:
                HoldItem.objects.create(hold=hold, **item)
            RetryRecord.objects.create(
                owner_hash=owner, operation="create_hold", key=key,
                request_fingerprint=fingerprint, hold=hold,
                expires_at=hold.expires_at + timedelta(days=1),
            )
    except IntegrityError:
        # The database refused: someone else took the hour a split second earlier.
        return error_response(409, "CONFLICT", "Someone else just took that hour. Please choose another.")

    return JsonResponse(serialize_hold(hold), status=201)

def read_hold(hold_id, owner, now):
    expire_old_holds(now)
    hold = Hold.objects.select_related("facility").filter(pk=hold_id, recovery_hash=owner).first()
    if hold is None:
        return error_response(404, "NOT_FOUND", "Hold not found.")
    if hold.state != "active":
        return error_response(410, "HOLD_EXPIRED", "This hold is no longer active.")
    return JsonResponse(serialize_hold(hold))


def release_hold(hold_id, owner, now):
    with transaction.atomic():
        hold = (
            Hold.objects.select_for_update(of=("self",))
            .filter(pk=hold_id, recovery_hash=owner)
            .first()
        )
        if hold is None:
            return error_response(404, "NOT_FOUND", "Hold not found.")
        if hold.state == "converted":
            return error_response(
                409, "CONFLICT", "This hold has already become a booking and can't be released."
            )
        if hold.state == "active":
            hold.items.update(active=False)
            hold.state = "released"
            hold.save(update_fields=["state"])
    # Releasing twice is safe: an already-released hold also ends up here.
    return HttpResponse(status=204)


def update_hold(request, hold_id, owner, now):
    key = request.headers.get("Idempotency-Key", "").strip()
    try:
        data = json.loads(request.body)
        if not isinstance(data, dict):
            raise ValueError
    except ValueError:
        return error_response(422, "INVALID_FIELDS", "The request body must be JSON.")

    slot_ids = data.get("slotIds")
    expected = data.get("revision")
    problems = {}
    if not 1 <= len(key) <= 200:
        problems["idempotencyKey"] = "An Idempotency-Key header is required."
    if (
        not isinstance(slot_ids, list)
        or not 1 <= len(slot_ids) <= MAX_HOURS_PER_HOLD
        or not all(isinstance(s, str) for s in slot_ids)
        or len(set(slot_ids)) != len(slot_ids)
    ):
        problems["slotIds"] = "Choose between 1 and 16 different hours."
    if not isinstance(expected, int) or isinstance(expected, bool) or expected < 1:
        problems["revision"] = "revision must be a positive whole number."
    if problems:
        return error_response(422, "INVALID_FIELDS", "Check the highlighted fields.", problems)

    fingerprint = hash_text(json.dumps(
        {"hold": str(hold_id), "revision": expected, "slots": sorted(slot_ids)}, sort_keys=True
    ))

    try:
        with transaction.atomic():
            expire_old_holds(now)
            hold = (
                Hold.objects.select_for_update(of=("self",))
                .select_related("facility")
                .filter(pk=hold_id, recovery_hash=owner)
                .first()
            )
            if hold is None:
                return error_response(404, "NOT_FOUND", "Hold not found.")
            if hold.state != "active":
                return error_response(410, "HOLD_EXPIRED", "This hold is no longer active.")

            earlier = RetryRecord.objects.filter(
                owner_hash=owner, operation="update_hold", key=key
            ).first()
            if earlier:
                if earlier.request_fingerprint != fingerprint:
                    return error_response(
                        422, "IDEMPOTENCY_KEY_REUSED",
                        "That Idempotency-Key was used for a different request.",
                    )
                return JsonResponse(serialize_hold(hold))

            if hold.mode != "court":
                return error_response(422, "INVALID_SELECTION", "Open Play holds can't be edited.")
            if (
                data.get("mode") != hold.mode
                or data.get("facilityId") != hold.facility_id
                or data.get("sport") != hold.sport
                or data.get("date") != hold.date.isoformat()
            ):
                return error_response(
                    422, "INVALID_SELECTION",
                    "A hold's date, sport and type can't change. Release it and start a new one.",
                )
            if expected != hold.revision:
                return error_response(
                    409, "REVISION_CONFLICT", "This hold changed. Reload the latest version."
                )

            tz = ZoneInfo(hold.facility.time_zone)
            items, problem = plan_court_items(hold.facility, hold.sport, hold.date, slot_ids, tz, now)
            if problem:
                status, code, message = problem
                return error_response(status, code, message)

            hold.items.all().delete()
            for item in items:
                HoldItem.objects.create(hold=hold, **item)
            hold.revision += 1
            hold.save(update_fields=["revision"])
            RetryRecord.objects.create(
                owner_hash=owner, operation="update_hold", key=key,
                request_fingerprint=fingerprint, hold=hold,
                expires_at=hold.expires_at + timedelta(days=1),
            )
    except IntegrityError:
        return error_response(
            409, "CONFLICT",
            "Someone else just took one of those hours. Your original selection is unchanged.",
        )

    return JsonResponse(serialize_hold(hold))


@csrf_exempt
@require_http_methods(["GET", "PATCH", "DELETE"])
def hold_detail(request, hold_id):
    credential = request.headers.get("X-Guest-Recovery", "").strip()
    if not 16 <= len(credential) <= 200:
        return error_response(404, "NOT_FOUND", "Hold not found.")
    owner = hash_text(credential)
    now = timezone.now()

    if request.method == "PATCH":
        return update_hold(request, hold_id, owner, now)
    if request.method == "DELETE":
        return release_hold(hold_id, owner, now)
    return read_hold(hold_id, owner, now)