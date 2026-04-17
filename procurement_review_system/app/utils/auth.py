from functools import wraps

from flask import abort, g, redirect, session, url_for

from app.extensions import db
from app.models import User


def load_current_user():
    user_id = session.get("user_id")
    g.current_user = db.session.get(User, user_id) if user_id else None
    return g.current_user


def login_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("auth.login"))
        load_current_user()
        return view_func(*args, **kwargs)

    return wrapper


def role_required(*role_names):
    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            user = load_current_user()
            if not user:
                return redirect(url_for("auth.login"))
            if role_names and not any(user.has_role(role_name) for role_name in role_names):
                abort(403)
            return view_func(*args, **kwargs)

        return wrapper

    return decorator
