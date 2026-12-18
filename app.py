import os
from datetime import timedelta
from pathlib import Path
from secrets import token_hex

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import LoginManager, current_user, login_required, login_user, logout_user
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError

from admin_panel import register_admin
from booking import (MAX_NIGHTS, MAX_PENDING_ORDERS, PAYMENT_WINDOW, add_demo_rates, add_demo_rooms,
                     expire_stale_orders, free_rooms, hotel_now, hotel_today, rate_for, release_nights,
                     room_is_free, rooms_left, save_room_nights, stage_room_nights, stay_dates)
from data import ROOMS
from forms import LoginForm, RegistrationForm
from front_desk import register_front_desk
from models import Reservation, Room, RoomNight, RoomRate, User, db

instance = Path(os.environ.get("HOOLAI_COURSE_INSTANCE", Path(__file__).parent / "instance"))
instance.mkdir(parents=True, exist_ok=True)
app = Flask(__name__, instance_path=str(instance.resolve()))
app.config["SECRET_KEY"] = os.environ.get("HOOLAI_SECRET_KEY") or token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///hotel.sqlite3"
app.config["SESSION_COOKIE_NAME"] = "hoolai_course_session"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=1)

CSRFProtect(app)
db.init_app(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
def check_schema():
    inspector = inspect(db.engine)
    for model in (User, Room, Reservation, RoomNight, RoomRate):
        table = model.__tablename__
        if not inspector.has_table(table):
            continue
        have = {column["name"] for column in inspector.get_columns(table)}
        missing = {column.name for column in model.__table__.columns} - have
        if missing:
            raise RuntimeError(
                f"{table} is missing {sorted(missing)}. The database in instance/ "
                f"comes from an older version. Delete instance/hotel.sqlite3 and start again."
            )

with app.app_context():
    db.create_all()
    check_schema()
    add_demo_rooms()
    add_demo_rates()

@login_manager.user_loader
def load_user(user_id):
    user = db.session.get(User, int(user_id))
    return user if user is not None and user.is_active else None

def find_room(room_id):
    for room in ROOMS:
        if room["id"] == room_id:
            return room
    return None

def sign_in(form):
    if not form.validate_on_submit():
        return False
    user = db.session.execute(db.select(User).where(User.email == form.email.data)).scalar_one_or_none()
    if user is None or not user.is_active or not user.check_password(form.password.data):
        form.password.errors.append("Incorrect email or password.")
        return False
    session.clear()
    login_user(user)
    session.permanent = True
    return True

@app.route("/")
def index():
    return render_template("home.html", rooms=ROOMS)

def room_search():
    expire_stale_orders()
    guests = request.args.get("guests", "1")
    check_in = request.args.get("check_in", "")
    check_out = request.args.get("check_out", "")
    result = {"guests": guests, "check_in": check_in, "check_out": check_out,
              "nights": None, "room_ids": [], "error": "", "left": {}, "total": {}}
    guest_options = [str(number) for number in range(1, 13)]
    if guests not in guest_options:
        result["error"] = "Choose a guest count from 1 to 12."
        return result
    arrival = None
    departure = None
    if check_in or check_out:
        try:
            arrival, departure = stay_dates(check_in, check_out)
        except ValueError as error:
            result["error"] = str(error)
            return result
        result["nights"] = (departure - arrival).days
    for room in ROOMS:
        left = rooms_left(room["id"], arrival, departure)
        if arrival is None or left:
            result["room_ids"].append(room["id"])
        result["left"][room["id"]] = left
        result["total"][room["id"]] = rooms_left(room["id"], None, None)
    return result

@app.route("/book", methods=["GET", "POST"])
def book():
    if current_user.is_authenticated:
        if current_user.role == "receptionist":
            return redirect(url_for("front_desk_panel"), code=303)
        if current_user.role == "admin":
            return redirect(url_for("admin_dashboard"), code=303)
        return render_template("member_rooms.html", rooms=ROOMS, search=room_search(),
                               rates={room["id"]: rate_for(room["id"]) for room in ROOMS},
                               today=hotel_today(),
                               tomorrow=(hotel_today() + timedelta(days=1)).isoformat())

    form = LoginForm()
    chosen = None
    show_login = not session.get("browse_as_guest")
    if request.method == "POST":
        show_login = True
        chosen = find_room(request.form.get("room"))
        if chosen and chosen["sold_out"]:
            chosen = None
        if request.form.get("action") == "login" and sign_in(form):
            return redirect(url_for("book"), code=303)
    return render_template("book.html", rooms=ROOMS, form=form, show_login=show_login, chosen=chosen,
                           rates={room["id"]: rate_for(room["id"]) for room in ROOMS})

@app.route("/guest", methods=["POST"])
def continue_as_guest():
    session["browse_as_guest"] = True
    room = find_room(request.form.get("preview"))
    if room:
        return redirect(url_for("room_preview", room_id=room["id"]), code=303)
    return redirect(url_for("book"), code=303)

@app.route("/api/member-rooms")
def member_rooms_api():
    if not current_user.is_authenticated:
        return jsonify(error="Please log in again to search rooms."), 401
    if current_user.role != "member":
        return jsonify(error="This search is for member accounts."), 403
    result = room_search()
    if result["error"]:
        return jsonify(error=result["error"]), 400
    return jsonify(room_ids=result["room_ids"], nights=result["nights"], left=result["left"])

@app.route("/reserve/<room_type>", methods=["POST"])
@login_required
def reserve_room(room_type):
    if current_user.role != "member":
        abort(403)
    room_type_info = find_room(room_type)
    if room_type_info is None:
        abort(404)
    guests = request.form.get("guests", "")
    if guests not in [str(number) for number in range(1, 13)]:
        flash("Choose a guest count from 1 to 12.")
        return redirect(url_for("book"), code=303)
    try:
        arrival, departure = stay_dates(request.form.get("check_in", ""), request.form.get("check_out", ""))
    except ValueError as error:
        flash(str(error))
        return redirect(url_for("book"), code=303)

    search_url = url_for("book", guests=guests, check_in=arrival.isoformat(), check_out=departure.isoformat())
    expire_stale_orders(keep_transaction=True)
    rooms_wanted = request.form.get("rooms", "1")
    if rooms_wanted not in ("1", "2", "3"):
        flash("Choose between 1 and 3 rooms.")
        return redirect(url_for("book"), code=303)
    rooms_wanted = int(rooms_wanted)

    unpaid = db.session.execute(db.select(Reservation).where(
        Reservation.user_id == current_user.id,
        Reservation.status == "pending",
    )).scalars().all()
    if len(unpaid) + rooms_wanted > MAX_PENDING_ORDERS:
        flash(f"You can hold at most {MAX_PENDING_ORDERS} unpaid rooms at once. "
              f"Pay for one, or wait for it to expire, before booking more.")
        return redirect(search_url, code=303)

    chosen = free_rooms(room_type, arrival, departure, rooms_wanted)
    if chosen is None:
        flash("There are not enough rooms of this type free for the whole stay. "
              "Try fewer rooms or other dates.")
        return redirect(search_url, code=303)

    amount = rate_for(room_type) * (departure - arrival).days
    for room in chosen:
        reservation = Reservation(user_id=current_user.id, room_id=room.id, check_in=arrival,
                                  check_out=departure, guests=int(guests), status="pending",
                                  expires_at=hotel_now() + PAYMENT_WINDOW,
                                  total=amount, due=amount)
        db.session.add(reservation)
        stage_room_nights(reservation, arrival, departure)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("One of those rooms was taken just now. Search again before booking.")
        return redirect(search_url, code=303)

    numbers = ", ".join(room.number for room in chosen)
    flash(f"Room {numbers} held for you. Pay ¥{amount * rooms_wanted} before the countdown ends, "
          f"or the booking times out.")
    if int(guests) > room_type_info["capacity"]:
        flash(f"Note: this room type is recommended for {room_type_info['capacity']} guests.")
    return redirect(url_for("reservations"), code=303)

@app.route("/preview/<room_id>", methods=["GET", "POST"])
def room_preview(room_id):
    room = find_room(room_id)
    if room is None:
        return redirect(url_for("book"))
    form = LoginForm()
    show_login = request.method == "POST" and not current_user.is_authenticated and not room["sold_out"]
    if show_login and request.form.get("action") == "login" and sign_in(form):
        return redirect(url_for("book"), code=303)
    return render_template("preview.html", room=room, preview=room, chosen=room, rate=rate_for(room["id"]),
                           form=form, show_login=show_login)

@app.route("/login", methods=["GET", "POST"])
def login():
    from_book = request.args.get("next") == "book"
    form = LoginForm()
    if current_user.is_authenticated or sign_in(form):
        if current_user.role == "receptionist":
            return redirect(url_for("front_desk_panel"), code=303)
        if current_user.role == "admin":
            return redirect(url_for("admin_dashboard"), code=303)
        if from_book:
            return redirect(url_for("book"), code=303)
        return redirect(url_for("reservations"), code=303)
    return render_template("login.html", form=form, from_book=from_book)

@app.route("/register", methods=["GET", "POST"])
def register():
    from_book = request.args.get("next") == "book"
    if current_user.is_authenticated:
        if from_book:
            return redirect(url_for("book"))
        return redirect(url_for("reservations"))
    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(name=form.name.data, email=form.email.data, role="member")
        user.set_password(form.password.data)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            form.email.errors.append("This email is already registered.")
        else:
            flash("Account created. You can now log in.")
            if from_book:
                return redirect(url_for("login", next="book"), code=303)
            return redirect(url_for("login"), code=303)
    return render_template("register.html", form=form, from_book=from_book)

@app.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You are logged out.")
    return redirect(url_for("index"), code=303)

@app.route("/reservations")
@login_required
def reservations():
    if current_user.role == "receptionist":
        return redirect(url_for("front_desk_panel"))
    expire_stale_orders()
    orders = db.session.execute(db.select(Reservation).where(
        Reservation.user_id == current_user.id,
        Reservation.hidden.is_(False),
    ).order_by(Reservation.id.desc())).scalars().all()
    room_names = {room["id"]: room["name"] for room in ROOMS}
    now = hotel_now()
    remaining = {order.id: max(0, int((order.expires_at - now).total_seconds()))
                 for order in orders
                 if order.expires_at is not None and (order.status == "pending" or order.due > 0)}
    min_checkout = {order.id: (order.check_out + timedelta(days=1)).isoformat()
                    for order in orders if order.status == "paid"}
    pending = [order for order in orders if order.status == "pending"]
    return render_template("reservations.html", orders=orders, room_names=room_names,
                           today=hotel_today(), remaining=remaining, min_checkout=min_checkout,
                           pending_count=len(pending), pending_total=sum(order.due for order in pending))

@app.route("/reservations/pay-all", methods=["POST"])
@login_required
def pay_all_reservations():
    if current_user.role != "member":
        abort(403)
    expire_stale_orders(keep_transaction=True)
    orders = db.session.execute(db.select(Reservation).where(
        Reservation.user_id == current_user.id,
        Reservation.status == "pending",
    )).scalars().all()
    if not orders:
        db.session.rollback()
        flash("There is nothing left to pay.")
        return redirect(url_for("reservations"), code=303)
    total = sum(order.due for order in orders)
    for order in orders:
        order.status = "paid"
        order.due = 0
        order.expires_at = None
    db.session.commit()
    flash(f"Payment received (demo) — ¥{total} for {len(orders)} room(s). They are now confirmed.")
    return redirect(url_for("reservations"), code=303)

@app.route("/reservations/<int:reservation_id>/pay", methods=["POST"])
@login_required
def pay_reservation(reservation_id):
    if current_user.role != "member":
        abort(403)
    expire_stale_orders(keep_transaction=True)
    order = db.session.get(Reservation, reservation_id)
    if order is None or order.user_id != current_user.id:
        abort(404)
    orders_url = url_for("reservations")
    if order.status == "pending":
        order.status = "paid"
        order.due = 0
        order.expires_at = None
        db.session.commit()
        flash(f"Payment received (demo) — ¥{order.total}. Order #{order.id} is confirmed.")
    elif order.status == "paid" and order.due > 0:
        order.due = 0
        order.hold_check_out = None
        order.expires_at = None
        db.session.commit()
        flash(f"Payment received (demo). Booking #{order.id} now runs to {order.check_out}.")
    elif order.status == "paid":
        flash("This booking is already paid.")
    else:
        flash("This booking has expired and can no longer be paid.")
    return redirect(orders_url, code=303)

@app.route("/reservations/<int:reservation_id>/delete", methods=["POST"])
@login_required
def delete_reservation(reservation_id):
    if current_user.role != "member":
        abort(403)
    order = db.session.get(Reservation, reservation_id)
    if order is None or order.user_id != current_user.id:
        abort(404)
    orders_url = url_for("reservations")
    if order.status == "pending":
        flash("Unpaid bookings should be cancelled, not deleted.")
        return redirect(orders_url, code=303)
    if order.status not in ("paid", "expired"):
        flash("This booking cannot be removed.")
        return redirect(orders_url, code=303)

    order.hidden = True
    db.session.commit()
    if order.status == "paid":
        flash(f"Booking #{reservation_id} was removed from your list. "
              f"Room {order.room.number} stays booked for those nights.")
    else:
        flash(f"Booking #{reservation_id} was removed from your list.")
    return redirect(orders_url, code=303)

@app.route("/reservations/<int:reservation_id>/extend", methods=["POST"])
@login_required
def extend_reservation(reservation_id):
    if current_user.role != "member":
        abort(403)
    expire_stale_orders(keep_transaction=True)
    order = db.session.get(Reservation, reservation_id)
    if order is None or order.user_id != current_user.id:
        abort(404)
    orders_url = url_for("reservations")
    if order.status != "paid":
        flash("Pay for this booking before extending it.")
        return redirect(orders_url, code=303)
    if order.due > 0:
        flash("Pay the outstanding balance for your last extension before adding more nights.")
        return redirect(orders_url, code=303)
    if order.checked_out_at is not None or order.check_out < hotel_today():
        flash("This stay has already ended and cannot be extended.")
        return redirect(orders_url, code=303)
    try:
        old_check_out, new_check_out = stay_dates(order.check_out.isoformat(), request.form.get("check_out", ""))
    except ValueError as error:
        flash(str(error))
        return redirect(orders_url, code=303)
    if (new_check_out - order.check_in).days > MAX_NIGHTS:
        flash(f"The demo supports stays up to {MAX_NIGHTS} nights in total.")
        return redirect(orders_url, code=303)

    number = order.room.number
    no_extension = f"Room {number} is not available for all the extra nights. Your original booking was not changed."
    if not room_is_free(order.room_id, old_check_out, new_check_out, except_order_id=order.id):
        flash(no_extension)
        return redirect(orders_url, code=303)

    extra = rate_for(order.room.room_type) * (new_check_out - old_check_out).days
    order.hold_check_out = old_check_out
    order.check_out = new_check_out
    order.total = (order.total or 0) + extra
    order.due = extra
    order.expires_at = hotel_now() + PAYMENT_WINDOW
    if not save_room_nights(order, old_check_out, new_check_out):
        flash(no_extension)
        return redirect(orders_url, code=303)
    flash(f"Room {number} is extended to {new_check_out}. The extra nights cost ¥{extra} — "
          f"pay within the countdown or the extension is undone.")
    return redirect(orders_url, code=303)

@app.route("/reservations/<int:reservation_id>/cancel", methods=["POST"])
@login_required
def cancel_reservation(reservation_id):
    if current_user.role != "member":
        abort(403)
    expire_stale_orders(keep_transaction=True)
    order = db.session.get(Reservation, reservation_id)
    if order is None or order.user_id != current_user.id:
        abort(404)
    orders_url = url_for("reservations")
    if order.status == "expired":
        flash("This booking already expired. Use Delete booking to remove it.")
        return redirect(orders_url, code=303)
    if order.status == "paid":
        flash("Paid bookings cannot be cancelled online. Please contact the front desk.")
        return redirect(orders_url, code=303)
    if order.check_in < hotel_today():
        flash("This stay has already started and cannot be cancelled online.")
        return redirect(orders_url, code=303)

    release_nights(order.id)
    order.status = "cancelled"
    order.expires_at = None
    order.hidden = True
    db.session.commit()
    flash(f"Booking #{reservation_id} was cancelled. Those nights can be booked again.")
    return redirect(orders_url, code=303)

@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", message=(
        "This page belongs to a different role. A member, receptionist and administrator each have their own workspace."
    )), 403

@app.route("/policies")
def policies():
    return render_template("page.html", title="Policies", image="policies.jpg", lines=[
        "Check in at the lobby inside the front door. You receive a key card at the front desk.",
        "Return the key card when you check out. Contact the hotel early if you need to change or cancel."
    ])

@app.route("/service")
def service():
    return render_template("page.html", title="Guest Service", image="service.jpg", lines=[
        "The front desk is on the ground floor and can answer questions about your stay.",
        "For help with a reservation, have your dates and room type ready."
    ])

register_front_desk(app)
register_admin(app)

if __name__ == "__main__":
    app.run(port=5003)
