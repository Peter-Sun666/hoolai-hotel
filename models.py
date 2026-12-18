import sqlite3

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import event
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()

@event.listens_for(Engine, "connect")
def enable_foreign_keys(connection, record):
    if isinstance(connection, sqlite3.Connection):
        connection.execute("PRAGMA foreign_keys=ON")

class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(254), nullable=False, unique=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="member")
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Room(db.Model):
    __tablename__ = "rooms"

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(10), nullable=False, unique=True)
    room_type = db.Column(db.String(30), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)

class Reservation(db.Model):
    __tablename__ = "reservations"
    __table_args__ = (db.CheckConstraint("check_out > check_in"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    room_id = db.Column(db.Integer, db.ForeignKey("rooms.id"), nullable=False)
    check_in = db.Column(db.Date, nullable=False)
    check_out = db.Column(db.Date, nullable=False)
    guests = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    expires_at = db.Column(db.DateTime, nullable=True)
    hidden = db.Column(db.Boolean, nullable=False, default=False)
    total = db.Column(db.Integer, nullable=True)
    due = db.Column(db.Integer, nullable=False, default=0)
    hold_check_out = db.Column(db.Date, nullable=True)
    guest_name = db.Column(db.String(80), nullable=True)
    checked_in_at = db.Column(db.DateTime, nullable=True)
    checked_out_at = db.Column(db.DateTime, nullable=True)
    deposit = db.Column(db.Integer, nullable=False, default=0)
    room = db.relationship("Room")
    user = db.relationship("User")

class RoomNight(db.Model):
    __tablename__ = "room_nights"

    room_id = db.Column(db.Integer, db.ForeignKey("rooms.id"), primary_key=True)
    night = db.Column(db.Date, primary_key=True)
    reservation_id = db.Column(db.Integer, db.ForeignKey("reservations.id"), nullable=False)
    reservation = db.relationship("Reservation")

class RoomBlock(db.Model):
    __tablename__ = "room_blocks"
    __table_args__ = (db.CheckConstraint("end_date > start_date"),)

    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("rooms.id"), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(160), nullable=False)
    released = db.Column(db.Boolean, nullable=False, default=False)

class RoomRate(db.Model):
    __tablename__ = "room_rates"

    room_type = db.Column(db.String(30), primary_key=True)
    rate = db.Column(db.Integer, nullable=False)
    version = db.Column(db.Integer, nullable=False, default=0)

class AuditLog(db.Model):
    __tablename__ = "audit_log"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    actor_name = db.Column(db.String(80), nullable=False)
    action = db.Column(db.String(60), nullable=False)
    detail = db.Column(db.String(400), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False)

class RoomMove(db.Model):
    __tablename__ = "room_moves"

    id = db.Column(db.Integer, primary_key=True)
    reservation_id = db.Column(db.Integer, db.ForeignKey("reservations.id"), nullable=False)
    from_room = db.Column(db.String(10), nullable=False)
    to_room = db.Column(db.String(10), nullable=False)
    reason = db.Column(db.String(160), nullable=False)
    moved_at = db.Column(db.DateTime, nullable=False)

class RoomCursor(db.Model):
    __tablename__ = "room_cursors"

    room_type = db.Column(db.String(30), primary_key=True)
    next_number = db.Column(db.String(10), nullable=False)
