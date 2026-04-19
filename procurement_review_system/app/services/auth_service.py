from werkzeug.security import check_password_hash

from app.extensions import db
from app.models import Role, User


class AuthService:
    @staticmethod
    def authenticate(username: str, password: str):
        user = User.query.filter_by(username=username.strip()).first()
        if not user or not user.is_active:
            return None
        if not check_password_hash(user.password_hash, password):
            return None
        return user

    @staticmethod
    def create_user(data: dict, role_names: list[str]):
        user = User(
            username=data["username"].strip(),
            full_name=data["full_name"].strip(),
            department=data.get("department", "").strip(),
            phone=data.get("phone", "").strip(),
            email=data.get("email", "").strip(),
            is_active=AuthService._normalize_bool(data.get("is_active", True)),
        )
        user.set_password(data["password"])
        user.roles = Role.query.filter(Role.name.in_(role_names)).all()
        db.session.add(user)
        db.session.commit()
        return user

    @staticmethod
    def update_user(user: User, data: dict, role_names: list[str]):
        user.full_name = data["full_name"].strip()
        user.department = data.get("department", "").strip()
        user.phone = data.get("phone", "").strip()
        user.email = data.get("email", "").strip()
        user.is_active = AuthService._normalize_bool(data.get("is_active"))
        if data.get("password"):
            user.set_password(data["password"])
        user.roles = Role.query.filter(Role.name.in_(role_names)).all()
        db.session.commit()
        return user

    @staticmethod
    def _normalize_bool(value):
        if isinstance(value, bool):
            return value
        return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}
