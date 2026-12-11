from flask_login import current_user

from booking import hotel_now
from models import AuditLog, db

def record(action, detail):
    signed_in = current_user.is_authenticated
    db.session.add(AuditLog(
        actor_id=current_user.id if signed_in else None,
        actor_name=current_user.name if signed_in else "system",
        action=action[:60],
        detail=detail[:400],
        created_at=hotel_now(),
    ))
