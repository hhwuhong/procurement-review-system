from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from app.extensions import db
from app.models import User
from app.services.auth_service import AuthService
from app.services.log_service import LogService
from app.utils.auth import load_current_user


auth_bp = Blueprint("auth", __name__)


@auth_bp.before_app_request
def before_request():
    load_current_user()


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = AuthService.authenticate(username, password)
        if user:
            session["user_id"] = user.id
            session["username"] = user.username
            LogService.record_operation(user, "登录", "认证", "用户登录系统")
            return redirect(url_for("dashboard.index"))
        flash("用户名或密码错误。", "danger")
    return render_template("auth/login.html")


@auth_bp.route("/logout")
def logout():
    user = db.session.get(User, session.get("user_id")) if session.get("user_id") else None
    if user:
        LogService.record_operation(user, "退出", "认证", "用户退出系统")
    session.clear()
    return redirect(url_for("auth.login"))
