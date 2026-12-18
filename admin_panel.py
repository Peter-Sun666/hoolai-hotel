import click
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from audit import record
from booking import hotel_today, rate_for
from data import ROOMS
from forms import RateForm, StaffForm
from models import AuditLog, Reservation, Room, RoomMove, RoomRate, User, db

ROOM_TYPES = {room["id"]: room for room in ROOMS}
ORDER_STATES = {"pending": "Awaiting payment", "paid": "Paid", "expired": "Expired", "cancelled": "Cancelled"}
STAFF_ROLES = {"receptionist": "Receptionist", "admin": "Administrator"}

def require_admin():
    if current_user.role != "admin":
        abort(403)

def staff_member(user_id):
    user = db.session.get(User, user_id)
    if user is None or user.role not in STAFF_ROLES:
        abort(404)
    return user

def register_admin(app):
    @app.route("/admin")
    @login_required
    def admin_dashboard():
        require_admin()
        today = hotel_today()
        rooms = db.session.scalars(db.select(Room)).all()
        orders = db.session.scalars(db.select(Reservation)).all()
        counts = {state: 0 for state in ORDER_STATES}
        for order in orders:
            counts[order.status] = counts.get(order.status, 0) + 1
        in_house = sum(1 for order in orders if order.checked_in_at and not order.checked_out_at)
        arrivals = sum(1 for order in orders if order.check_in == today and not order.checked_in_at
                       and order.status in ("paid", "pending"))
        revenue = sum(order.total or 0 for order in orders if order.status == "paid")
        recent = db.session.scalars(db.select(AuditLog).order_by(AuditLog.id.desc()).limit(8)).all()
        staff = db.session.scalars(db.select(User).where(User.role.in_(STAFF_ROLES))).all()
        return render_template("admin_dashboard.html", today=today, rooms=rooms, counts=counts,
                               total_orders=len(orders), in_house=in_house, arrivals=arrivals,
                               revenue=revenue, recent=recent, staff=staff, states=ORDER_STATES)

    @app.route("/admin/staff", methods=["GET", "POST"])
    @login_required
    def admin_staff():
        require_admin()
        form = StaffForm()
        if form.validate_on_submit():
            if db.session.scalar(db.select(User).where(User.email == form.email.data)) is not None:
                form.email.errors.append("That email already has an account.")
            else:
                user = User(name=form.name.data, email=form.email.data, role=form.role.data)
                user.set_password(form.password.data)
                db.session.add(user)
                record("staff.created", f"{form.role.data} {form.email.data} created by {current_user.email}")
                db.session.commit()
                flash(f"{STAFF_ROLES[user.role]} account created for {user.email}.")
                return redirect(url_for("admin_staff"), code=303)
        staff = db.session.scalars(db.select(User).where(
            User.role.in_(STAFF_ROLES)).order_by(User.role, User.name)).all()
        return render_template("admin_staff.html", form=form, staff=staff, roles=STAFF_ROLES)

    @app.route("/admin/staff/<int:user_id>/toggle", methods=["POST"])
    @login_required
    def admin_staff_toggle(user_id):
        require_admin()
        user = staff_member(user_id)
        if user.id == current_user.id:
            flash("You cannot disable your own account.")
            return redirect(url_for("admin_staff"), code=303)
        user.is_active = not user.is_active
        state = "enabled" if user.is_active else "disabled"
        record("staff.toggled", f"{user.email} {state} by {current_user.email}")
        db.session.commit()
        flash(f"{user.name} is now {state}. Disabled staff are signed out on their next request.")
        return redirect(url_for("admin_staff"), code=303)

    @app.route("/admin/rooms")
    @login_required
    def admin_rooms():
        require_admin()
        rooms = db.session.scalars(db.select(Room).order_by(Room.number)).all()
        grouped = {key: [room for room in rooms if room.room_type == key] for key in ROOM_TYPES}
        return render_template("admin_rooms.html", grouped=grouped, room_types=ROOM_TYPES)

    @app.route("/admin/rooms/<int:room_id>/toggle", methods=["POST"])
    @login_required
    def admin_room_toggle(room_id):
        require_admin()
        room = db.session.get(Room, room_id)
        if room is None:
            abort(404)
        room.active = not room.active
        state = "reopened" if room.active else "closed"
        record("room.toggled", f"Room {room.number} {state} by {current_user.email}")
        db.session.commit()
        flash(f"Room {room.number} is now {state}. Closed rooms are not offered in either booking screen.")
        return redirect(url_for("admin_rooms"), code=303)

    @app.route("/admin/rates", methods=["GET", "POST"])
    @login_required
    def admin_rates():
        require_admin()
        rows = {key: db.session.get(RoomRate, key) for key in ROOM_TYPES}
        current = {key: (rows[key].rate if rows[key] is not None else rate_for(key))
                   for key in ROOM_TYPES}
        current_versions = {key: (rows[key].version if rows[key] is not None else 0)
                            for key in ROOM_TYPES}
        form = RateForm(data={"standard": current["standard"], "deluxe": current["deluxe"],
                              "family": current["family"]})
        if request.method == "POST":
            versions = {key: request.form.get("version_" + key, "") for key in ROOM_TYPES}
        else:
            versions = {key: str(current_versions[key]) for key in ROOM_TYPES}
        if form.validate_on_submit():
            conflict = False
            for key in ROOM_TYPES:
                row = rows[key]
                submitted = versions[key]
                if row is None or submitted is None or not submitted.isdigit() or int(submitted) != row.version:
                    conflict = True
                    break
            if conflict:
                db.session.rollback()
                flash("Prices were changed by another administrator. Reload the page and try again.")
                return redirect(url_for("admin_rates"), code=303)

            changes = []
            for key in ROOM_TYPES:
                new_rate = getattr(form, key).data
                if new_rate != current[key]:
                    row = rows[key]
                    result = db.session.execute(
                        db.update(RoomRate)
                        .where(RoomRate.room_type == key, RoomRate.version == row.version)
                        .values(rate=new_rate, version=row.version + 1)
                    )
                    if result.rowcount != 1:
                        db.session.rollback()
                        flash("Prices were changed by another administrator. Reload the page and try again.")
                        return redirect(url_for("admin_rates"), code=303)
                    changes.append(f"{key} ¥{current[key]} → ¥{new_rate}")
            if changes:
                record("rates.changed", "; ".join(changes) + f" by {current_user.email}")
                db.session.commit()
                flash("Prices updated. Existing bookings keep the price they agreed.")
            else:
                flash("Prices were not changed.")
            return redirect(url_for("admin_rates"), code=303)
        booked = db.session.scalars(db.select(Reservation).where(
            Reservation.status == "paid").order_by(Reservation.id.desc()).limit(5)).all()
        return render_template("admin_rates.html", form=form, current=current,
                               rates=current, room_types=ROOM_TYPES, booked=booked,
                               versions=versions)

    @app.route("/admin/orders")
    @login_required
    def admin_orders():
        require_admin()
        query = request.args.get("q", "").strip()[:80]
        status = request.args.get("status", "")
        orders = db.session.scalars(db.select(Reservation).order_by(Reservation.id.desc())).all()
        if status in ORDER_STATES:
            orders = [order for order in orders if order.status == status]
        if query:
            wanted = query.removeprefix("#")
            orders = [order for order in orders if wanted == str(order.id) or wanted == order.room.number
                      or query.lower() in (order.guest_name or order.user.name).lower()
                      or query.lower() in order.user.email.lower()]
        return render_template("admin_orders.html", orders=orders, query=query, status=status, states=ORDER_STATES)

    @app.route("/admin/orders/<int:order_id>")
    @login_required
    def admin_order(order_id):
        require_admin()
        order = db.session.get(Reservation, order_id)
        if order is None:
            abort(404)
        moves = db.session.scalars(db.select(RoomMove).where(
            RoomMove.reservation_id == order_id).order_by(RoomMove.id.desc())).all()
        return render_template("admin_order.html", order=order, states=ORDER_STATES, moves=moves,
                               room_type=ROOM_TYPES[order.room.room_type])

    @app.route("/admin/audit")
    @login_required
    def admin_audit():
        require_admin()
        action = request.args.get("action", "").strip()[:60]
        entries = db.session.scalars(db.select(AuditLog).order_by(AuditLog.id.desc()).limit(300)).all()
        if action:
            entries = [entry for entry in entries if entry.action == action]
        actions = sorted({entry.action for entry in db.session.scalars(db.select(AuditLog)).all()})
        return render_template("admin_audit.html", entries=entries, action=action, actions=actions)

    @app.cli.command("create-admin")
    @click.argument("email")
    @click.option("--name", prompt="Administrator name")
    @click.password_option()
    def create_admin(email, name, password):
        email = email.strip().lower()
        name = name.strip()
        if not name or len(name) > 80 or not 15 <= len(password) <= 128:
            raise click.ClickException("Enter a name (up to 80 characters) and a password of 15–128 characters.")
        user = User(name=name, email=email, role="admin")
        user.set_password(password)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException("That email is already registered.") from None
        click.echo("Administrator account created.")
