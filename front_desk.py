import click
from email_validator import EmailNotValidError, validate_email
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from audit import record
from booking import (available_room, expire_stale_orders, hotel_now, hotel_today, rate_for,
                     release_nights, room_is_free, save_room_nights, stay_dates)
from data import ROOMS
from forms import CheckInForm, RoomBlockForm, RoomMoveForm, WalkInForm
from models import Reservation, Room, RoomBlock, RoomMove, RoomNight, User, db

ROOM_TYPES = {room["id"]: room for room in ROOMS}
ROOM_STATES = {"available": "Available", "reserved": "Reserved", "occupied": "Occupied", "maintenance": "Out of service"}

def require_receptionist():
    if current_user.role != "receptionist":
        abort(403)

def get_order(order_id):
    order = db.session.get(Reservation, order_id)
    if order is None:
        abort(404)
    return order

def order_back(order_id, message):
    flash(message)
    return redirect(url_for("desk_order", order_id=order_id), code=303)

def guest_name(order):
    return order.guest_name or order.user.name

def check_in_ready(order, today):
    return (order.status == "paid" and order.due == 0 and order.checked_in_at is None
            and order.checked_out_at is None and order.check_in <= today < order.check_out)

def can_cancel(order, today):
    return (order.checked_in_at is None
            and order.status in ("pending", "paid")
            and order.check_in >= today)

def move_start(order, today):
    if order.status != "paid" or order.due > 0 or order.checked_out_at or order.check_out <= today:
        return None
    return max(order.check_in, today)

def move_form(order, today):
    form = RoomMoveForm()
    start = move_start(order, today)
    if start is not None:
        rooms = db.session.scalars(db.select(Room).where(
            Room.room_type == order.room.room_type, Room.id != order.room_id
        ).order_by(Room.number)).all()
        form.room_id.choices = [(room.id, room.number) for room in rooms
                                if room_is_free(room.id, start, order.check_out)]
    return form

def room_board(today):
    rooms = db.session.scalars(db.select(Room).order_by(Room.number)).all()
    reserved = set(db.session.scalars(db.select(RoomNight.room_id).where(RoomNight.night == today)))
    occupied = set(db.session.scalars(db.select(Reservation.room_id).where(
        Reservation.checked_in_at.is_not(None), Reservation.checked_out_at.is_(None)
    )))
    blocked = set(db.session.scalars(db.select(RoomBlock.room_id).where(
        RoomBlock.released.is_(False), RoomBlock.start_date <= today, RoomBlock.end_date > today
    )))
    entries = []
    counts = {state: 0 for state in ROOM_STATES}
    for room in rooms:
        state = "available"
        if room.id in occupied:
            state = "occupied"
        elif room.id in blocked:
            state = "maintenance"
        elif room.id in reserved:
            state = "reserved"
        entries.append({"id": room.id, "number": room.number, "type": room.room_type,
                        "status": state, "label": ROOM_STATES[state]})
        counts[state] += 1
    return entries, counts

def register_front_desk(app):
    @app.route("/front-desk")
    @login_required
    def front_desk_panel():
        require_receptionist()
        expire_stale_orders()
        today = hotel_today()
        query = request.args.get("q", "").strip()[:80]
        all_orders = db.session.scalars(db.select(Reservation).order_by(Reservation.id.desc())).all()
        arrivals = []
        departures = []
        results = []
        in_house = []
        checked_out_today = []
        for order in all_orders:
            if order.check_in == today and order.status in ("paid", "pending") and order.checked_in_at is None:
                arrivals.append(order)
            expected_departure = order.hold_check_out or order.check_out
            if order.checked_in_at and order.checked_out_at is None and expected_departure <= today:
                departures.append(order)
            if order.checked_in_at and order.checked_out_at is None:
                in_house.append(order)
            if order.checked_out_at is not None and order.checked_out_at.date() == today:
                checked_out_today.append(order)
            if query and (query.removeprefix("#") == str(order.id) or query == order.room.number
                          or query.lower() in guest_name(order).lower()):
                results.append(order)
        rooms, counts = room_board(today)
        return render_template("front_desk.html", today=today, query=query, arrivals=arrivals,
                               departures=departures, in_house=in_house,
                               checked_out_today=checked_out_today,
                               results=results, rooms=rooms,
                               room_types=ROOM_TYPES,
                               counts=counts, states=ROOM_STATES)

    @app.route("/front-desk/room-status")
    @login_required
    def desk_room_status():
        require_receptionist()
        expire_stale_orders()
        today = hotel_today()
        rooms, counts = room_board(today)
        return jsonify(today=today.isoformat(), rooms=rooms, counts=counts)

    @app.route("/front-desk/orders/<int:order_id>")
    @login_required
    def desk_order(order_id):
        require_receptionist()
        expire_stale_orders()
        order = get_order(order_id)
        today = hotel_today()
        moves = db.session.scalars(db.select(RoomMove).where(
            RoomMove.reservation_id == order.id).order_by(RoomMove.id.desc())).all()
        return render_template("desk_order.html", order=order, guest=guest_name(order),
                               room_type=ROOM_TYPES[order.room.room_type],
                               check_form=CheckInForm(), move_form=move_form(order, today),
                               can_check_in=check_in_ready(order, today),
                               can_cancel=can_cancel(order, today), moves=moves, today=today)

    @app.route("/front-desk/walk-in", methods=["GET", "POST"])
    @login_required
    def desk_walk_in():
        require_receptionist()
        form = WalkInForm()
        form.room_type.choices = [(key, room["name"]) for key, room in ROOM_TYPES.items()]
        if form.validate_on_submit():
            try:
                start, end = stay_dates(form.check_in.data.isoformat(), form.check_out.data.isoformat())
            except ValueError as error:
                form.check_out.errors.append(str(error))
            else:
                expire_stale_orders(keep_transaction=True)
                room = available_room(form.room_type.data, start, end)
                if room is None:
                    db.session.rollback()
                    form.room_type.errors.append("No room of this type is free for the whole stay.")
                else:
                    total = rate_for(room.room_type) * (end - start).days
                    order = Reservation(user_id=current_user.id, guest_name=form.guest_name.data,
                                        room_id=room.id, check_in=start, check_out=end,
                                        guests=form.guests.data, total=total, due=0, status="paid")
                    db.session.add(order)
                    if save_room_nights(order, start, end):
                        return order_back(order.id, "Walk-in saved as paid at the desk (demo). Check in when the guest is ready.")
                    form.room_type.errors.append("The room is no longer free. Choose another date or room type.")
        return render_template("desk_walk_in.html", form=form, today=hotel_today())

    @app.route("/front-desk/orders/<int:order_id>/check-in", methods=["POST"])
    @login_required
    def desk_check_in(order_id):
        require_receptionist()
        expire_stale_orders(keep_transaction=True)
        order = get_order(order_id)
        today = hotel_today()
        form = CheckInForm()
        if not check_in_ready(order, today):
            return order_back(order.id, "Check-in needs a fully paid booking within its stay dates that has not already checked in.")
        if not form.validate_on_submit():
            return order_back(order.id, "Verify the guest's ID in person and enter a valid deposit of 0 or more.")
        if not room_is_free(order.room_id, today, order.check_out, except_order_id=order.id):
            return order_back(order.id, "The room is not ready. Check the previous guest out or change to a free room.")
        if order.checked_in_at is not None:
            return order_back(order.id, "This guest is already checked in.")
        order.checked_in_at = hotel_now()
        order.deposit = form.deposit.data
        record("booking.check_in", f"Order #{order.id}, room {order.room.number}, deposit {form.deposit.data}")
        db.session.commit()
        return order_back(order.id, "Checked in. The room is now occupied.")
    @app.route("/front-desk/orders/<int:order_id>/check-out", methods=["POST"])
    @login_required
    def desk_check_out(order_id):
        require_receptionist()
        expire_stale_orders(keep_transaction=True)
        order = get_order(order_id)
        if order.checked_in_at is None or order.checked_out_at is not None:
            return order_back(order.id, "Only a guest who is checked in can be checked out.")
        today = hotel_today()
        if order.checked_out_at is not None:
            return order_back(order.id, "This guest is already checked out.")
        order.checked_out_at = hotel_now()
        release_nights(order.id, from_night=today)
        if order.hold_check_out is not None:
            order.check_out = order.hold_check_out
            order.total -= order.due
            order.due = 0
            order.hold_check_out = None
            order.expires_at = None
        record("booking.check_out", f"Order #{order.id}, room {order.room.number}, unused nights from {today} released")
        db.session.commit()
        return order_back(order.id, "Checked out. Any unused nights were released; no refund was issued in this demo.")

    @app.route("/front-desk/orders/<int:order_id>/cancel", methods=["POST"])
    @login_required
    def desk_cancel(order_id):
        require_receptionist()
        expire_stale_orders(keep_transaction=True)
        order = get_order(order_id)
        today = hotel_today()
        if not can_cancel(order, today):
            return order_back(order.id, "Only a booking that has not started and is not checked in can be cancelled at the desk.")
        was_paid = order.status == "paid"
        release_nights(order.id)
        order.status = "cancelled"
        order.expires_at = None
        record("booking.cancelled", f"Order #{order.id} cancelled at the desk; nights released")
        db.session.commit()
        if was_paid:
            return order_back(order.id, "Booking cancelled and its nights went back on sale. This demo issues no refunds.")
        return order_back(order.id, "Booking cancelled. Those nights can be booked again.")

    @app.route("/front-desk/orders/<int:order_id>/move", methods=["POST"])
    @login_required
    def desk_move(order_id):
        require_receptionist()
        expire_stale_orders(keep_transaction=True)
        order = get_order(order_id)
        today = hotel_today()
        start = move_start(order, today)
        if start is None:
            return order_back(order.id, "Only a fully paid booking with nights remaining can be moved.")
        form = move_form(order, today)
        if not form.validate_on_submit():
            return order_back(order.id, "Choose a free room of the same type and enter a reason. Nothing was moved.")
        target = db.session.get(Room, form.room_id.data)
        old_number = order.room.number
        new_number = target.number
        release_nights(order.id, from_night=start)
        order.room_id = target.id
        db.session.add(RoomMove(reservation_id=order.id, from_room=old_number, to_room=new_number,
                                reason=form.reason.data, moved_at=hotel_now()))
        if not save_room_nights(order, start, order.check_out):
            return order_back(order.id, "The new room is no longer free. The original room was kept.")
        record("booking.moved", f"Order #{order.id}: {old_number} -> {new_number}, reason: {form.reason.data}")
        return order_back(order.id, f"Moved to room {new_number}. Previously used nights and the price are unchanged.")

    @app.route("/front-desk/rooms/<int:room_id>", methods=["GET", "POST"])
    @login_required
    def desk_room(room_id):
        require_receptionist()
        form = RoomBlockForm()
        valid = form.validate_on_submit()
        expire_stale_orders(keep_transaction=valid)
        room = db.session.get(Room, room_id)
        if room is None:
            abort(404)
        today = hotel_today()
        if valid:
            start, end = form.start_date.data, form.end_date.data
            if start < today or end <= start:
                form.end_date.errors.append("Start today or later, and end on a later date.")
            elif not room_is_free(room.id, start, end):
                form.end_date.errors.append("The room has a guest, reservation or another block on those dates.")
            else:
                db.session.add(RoomBlock(room_id=room.id, start_date=start, end_date=end, reason=form.reason.data))
                record("room.blocked", f"Room {room.number} out of service {start} to {end}: {form.reason.data}")
                db.session.commit()
                flash(f"Room {room.number} is out of service for the selected dates in both booking screens.")
                return redirect(url_for("desk_room", room_id=room_id), code=303)
            db.session.rollback()
        blocks = db.session.scalars(db.select(RoomBlock).where(RoomBlock.room_id == room_id)
                                   .order_by(RoomBlock.start_date.desc())).all()
        return render_template("desk_room.html", room=room, form=form, today=today, blocks=blocks,
                               room_type=ROOM_TYPES[room.room_type])

    @app.route("/front-desk/blocks/<int:block_id>/release", methods=["POST"])
    @login_required
    def desk_release_block(block_id):
        require_receptionist()
        expire_stale_orders(keep_transaction=True)
        block = db.session.get(RoomBlock, block_id)
        if block is None:
            abort(404)
        if not block.released and block.end_date > hotel_today():
            block.released = True
            record("room.unblocked", f"Room block #{block.id} released, room {block.room_id}")
            db.session.commit()
            flash("Maintenance block released. The room can be offered on free dates again.")
        return redirect(url_for("desk_room", room_id=block.room_id), code=303)

    @app.cli.command("create-receptionist")
    @click.argument("email")
    @click.option("--name", prompt="Staff name")
    @click.password_option()
    def create_receptionist(email, name, password):
        name = name.strip()
        email = email.strip().lower()
        try:
            validate_email(email, check_deliverability=False)
        except EmailNotValidError:
            raise click.ClickException("Enter a valid email address.") from None
        if not name or len(name) > 80 or not 15 <= len(password) <= 128:
            raise click.ClickException("Enter a staff name (up to 80 characters) and a password of 15–128 characters.")
        user = User(name=name, email=email, role="receptionist")
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException("That email is already registered. Use a separate staff email.") from None
        click.echo("Front-desk account created.")
