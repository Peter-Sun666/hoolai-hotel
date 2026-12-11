import os
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError

from data import ROOMS
from models import Reservation, Room, RoomBlock, RoomCursor, RoomNight, RoomRate, db

DEFAULT_RATES = {room["id"]: room["rate"] for room in ROOMS}

MAX_NIGHTS = 30
MAX_PENDING_ORDERS = 3
ROOMS_PER_TYPE = 20
DEMO_ROOMS = [
    (f"{base + offset}", room_type)
    for room_type, base in (("standard", 101), ("deluxe", 201), ("family", 301))
    for offset in range(ROOMS_PER_TYPE)
]

PAYMENT_WINDOW = timedelta(seconds=int(os.environ.get("HOOLAI_PAYMENT_SECONDS", "120")))

HOTEL_TZ = timezone(timedelta(hours=8))

def hotel_today():
    return datetime.now(HOTEL_TZ).date()

def hotel_now():
    return datetime.now(HOTEL_TZ).replace(tzinfo=None)

def release_nights(order_id, from_night=None):
    nights = db.session.scalars(db.select(RoomNight).where(
        RoomNight.reservation_id == order_id)).all()
    for night in nights:
        if from_night is None or night.night >= from_night:
            db.session.delete(night)

def expire_stale_orders(keep_transaction=False):
    now = hotel_now()
    stale = db.session.execute(db.select(Reservation).where(
        Reservation.status == "pending",
        Reservation.expires_at.is_not(None),
        Reservation.expires_at <= now,
    )).scalars().all()
    for order in stale:
        release_nights(order.id)
        order.status = "expired"
        order.expires_at = None
        order.due = 0

    unpaid_extension = db.session.execute(db.select(Reservation).where(
        Reservation.status == "paid",
        Reservation.due > 0,
        Reservation.expires_at.is_not(None),
        Reservation.expires_at <= now,
    )).scalars().all()
    for order in unpaid_extension:
        old_check_out = order.hold_check_out
        if old_check_out is not None:
            release_nights(order.id, from_night=old_check_out)
            order.check_out = old_check_out
            order.total = order.total - order.due
        order.due = 0
        order.hold_check_out = None
        order.expires_at = None

    if not keep_transaction:
        db.session.commit()
    return len(stale) + len(unpaid_extension)

def add_demo_rooms():
    for number, room_type in DEMO_ROOMS:
        room = db.session.execute(db.select(Room).where(Room.number == number)).scalar_one_or_none()
        if room is None:
            db.session.add(Room(number=number, room_type=room_type))
    db.session.commit()

def add_demo_rates():
    for room_type, rate in DEFAULT_RATES.items():
        if db.session.get(RoomRate, room_type) is None:
            db.session.add(RoomRate(room_type=room_type, rate=rate))
    db.session.commit()

def rate_for(room_type):
    row = db.session.get(RoomRate, room_type)
    return row.rate if row is not None else DEFAULT_RATES.get(room_type, 0)

def stay_dates(check_in, check_out):
    try:
        arrival = date.fromisoformat(check_in)
        departure = date.fromisoformat(check_out)
    except ValueError:
        raise ValueError("Choose both a valid check-in and a valid check-out date.") from None
    if check_in != arrival.isoformat() or check_out != departure.isoformat():
        raise ValueError("Choose both a valid check-in and a valid check-out date.")
    if arrival < hotel_today():
        raise ValueError("Choose a check-in date of today or later.")
    if departure <= arrival:
        raise ValueError("Check-out must be after check-in.")
    if (departure - arrival).days > MAX_NIGHTS:
        raise ValueError(f"The demo supports stays up to {MAX_NIGHTS} nights.")
    return arrival, departure

def maintenance_conflict(room_id, arrival, departure):
    return db.session.scalar(db.select(RoomBlock).where(
        RoomBlock.room_id == room_id,
        RoomBlock.released.is_(False),
        RoomBlock.start_date < departure,
        RoomBlock.end_date > arrival,
    ).limit(1)) is not None

def room_in_use(room_id, except_order_id=None):
    query = db.select(Reservation).where(
        Reservation.room_id == room_id,
        Reservation.checked_in_at.is_not(None),
        Reservation.checked_out_at.is_(None),
    )
    if except_order_id is not None:
        query = query.where(Reservation.id != except_order_id)
    return db.session.scalar(query.limit(1)) is not None

def room_is_free(room_id, arrival, departure, except_order_id=None):
    if maintenance_conflict(room_id, arrival, departure):
        return False
    if arrival <= hotel_today() < departure and room_in_use(room_id, except_order_id):
        return False
    nights = db.select(RoomNight).where(
        RoomNight.room_id == room_id, RoomNight.night >= arrival, RoomNight.night < departure
    )
    if except_order_id is not None:
        nights = nights.where(RoomNight.reservation_id != except_order_id)
    return db.session.scalar(nights.limit(1)) is None

def cursor_start(room_type, rooms):
    row = db.session.get(RoomCursor, room_type)
    if row is not None and any(room.number == row.next_number for room in rooms):
        return row.next_number
    return rooms[0].number

def advance_cursor(room_type, rooms, chosen):
    numbers = [room.number for room in rooms]
    following = numbers[(numbers.index(chosen[-1].number) + 1) % len(numbers)]
    row = db.session.get(RoomCursor, room_type)
    if row is None:
        db.session.add(RoomCursor(room_type=room_type, next_number=following))
    else:
        row.next_number = following

def taken_nights(room_id, window_start, window_end):
    taken = set(db.session.scalars(db.select(RoomNight.night).where(
        RoomNight.room_id == room_id,
        RoomNight.night >= window_start,
        RoomNight.night < window_end,
    )))
    for block in db.session.scalars(db.select(RoomBlock).where(
        RoomBlock.room_id == room_id, RoomBlock.released.is_(False))):
        night = block.start_date
        while night < block.end_date:
            if window_start <= night < window_end:
                taken.add(night)
            night += timedelta(days=1)
    return taken

def contiguous_free(room_id, arrival, departure, horizon=120):
    window_start = arrival - timedelta(days=horizon)
    window_end = departure + timedelta(days=horizon)
    taken = taken_nights(room_id, window_start, window_end)

    left = 0
    night = arrival - timedelta(days=1)
    while night >= window_start and night not in taken:
        left += 1
        night -= timedelta(days=1)
    right = 0
    night = departure
    while night < window_end and night not in taken:
        right += 1
        night += timedelta(days=1)
    return left, right

def free_rooms(room_type, arrival, departure, count):
    rooms = db.session.execute(db.select(Room).where(
        Room.room_type == room_type, Room.active.is_(True)).order_by(Room.number)).scalars().all()
    free = [room for room in rooms if room_is_free(room.id, arrival, departure)]
    if len(free) < count:
        return None
    start = cursor_start(room_type, rooms)
    order = {room.number: position for position, room in enumerate(rooms)}
    nights = (departure - arrival).days
    scored = []
    for room in free:
        left, right = contiguous_free(room.id, arrival, departure)
        block = left + nights + right
        opens_gap = left > 0 and right > 0
        ring_position = (order[room.number] - order[start]) % len(rooms)
        scored.append(((block, opens_gap, -max(left, right), ring_position), room))
    scored.sort(key=lambda pair: pair[0])
    chosen = [room for _, room in scored[:count]]
    advance_cursor(room_type, rooms, chosen)
    return chosen

def available_room(room_type, arrival, departure):
    rooms = free_rooms(room_type, arrival, departure, 1)
    return rooms[0] if rooms else None

def rooms_left(room_type, arrival, departure):
    rooms = db.session.execute(db.select(Room).where(
        Room.room_type == room_type, Room.active.is_(True))).scalars().all()
    if arrival is None or departure is None:
        return len(rooms)
    booked = db.session.execute(db.select(RoomNight).where(
        RoomNight.room_id.in_([room.id for room in rooms]),
        RoomNight.night >= arrival,
        RoomNight.night < departure,
    )).scalars().all()
    busy = {night.room_id for night in booked}
    blocked = db.session.scalars(db.select(RoomBlock.room_id).where(
        RoomBlock.room_id.in_([room.id for room in rooms]),
        RoomBlock.released.is_(False), RoomBlock.start_date < departure, RoomBlock.end_date > arrival,
    ))
    busy.update(blocked)
    if arrival <= hotel_today() < departure:
        active = db.session.scalars(db.select(Reservation.room_id).where(
            Reservation.room_id.in_([room.id for room in rooms]),
            Reservation.checked_in_at.is_not(None), Reservation.checked_out_at.is_(None),
        ))
        busy.update(active)
    return len(rooms) - len(busy)

def stage_room_nights(reservation, arrival, departure):
    night = arrival
    while night < departure:
        db.session.add(RoomNight(room_id=reservation.room_id, night=night, reservation=reservation))
        night += timedelta(days=1)

def save_room_nights(reservation, arrival, departure):
    stage_room_nights(reservation, arrival, departure)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return False
    return True
