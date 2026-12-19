import hmac
import re
import secrets
from datetime import timedelta
from hashlib import sha256
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (create_access_token, get_jwt_identity, jwt_required, set_access_cookies,
                                unset_jwt_cookies)
from sqlalchemy.exc import IntegrityError
from ..extensions import db, limiter
from ..models import Application, EmailCode, Submission, User, _utcnow
from ..services import email_check, mailer

auth_bp = Blueprint("auth", __name__)
EMAIL = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
CODE_MINUTES, MAX_ATTEMPTS, RESEND_SECONDS = 10, 5, 30


def password_problems(password):
    problems = []
    if len(password) < 8:
        problems.append("at least 8 characters")
    if len(password) > 128:
        problems.append("no more than 128 characters")
    if not re.search(r"[A-Z]", password):
        problems.append("an uppercase letter")
    if not re.search(r"[a-z]", password):
        problems.append("a lowercase letter")
    if not re.search(r"\d", password):
        problems.append("a number")
    if not re.search(r"[^A-Za-z0-9]", password):
        problems.append("a special character")
    return problems


def _body():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _credentials():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, None, "Request body must be valid JSON"
    email, password = data.get("email"), data.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return None, None, "Email and password must be text"
    return email.strip().lower(), password, None


def _hash(email, code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(), f"{email}:{code}".encode(), sha256).hexdigest()


def _issue_code(email):
    EmailCode.query.filter_by(email=email).delete()
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.session.add(EmailCode(email=email, code_hash=_hash(email, code),
                             expires_at=_utcnow() + timedelta(minutes=CODE_MINUTES)))
    db.session.commit()
    return mailer.send_code(current_app.config, email, code)


def _login_response(user, status=200):
    """JSON for API clients, plus the httpOnly session cookie that the browser app uses."""
    token = create_access_token(identity=str(user.id))
    response = jsonify({"access_token": token, "email": user.email})
    set_access_cookies(response, token)
    response.status_code = status
    return response


def _limit(name):
    return lambda: current_app.config[name]


@auth_bp.post("/register")
@limiter.limit(_limit("REGISTER_RATE_LIMIT"))
def register():
    email, password, error = _credentials()
    if error:
        return jsonify({"error": error}), 400
    if len(email) > 120 or not EMAIL.match(email):
        return jsonify({"error": "Enter a valid email address, like name@example.com"}), 400
    problem = email_check.check_email(email, current_app.config.get("CHECK_EMAIL_DOMAIN", True))
    if problem:
        return jsonify({"error": problem}), 400
    problems = password_problems(password)
    if problems:
        return jsonify({"error": "Password needs " + ", ".join(problems)}), 400

    user = User.query.filter_by(email=email).first()
    if user and user.email_verified:
        return jsonify({"error": "An account with this email already exists. Sign in instead.", "code": "exists"}), 409
    if user:
        record = EmailCode.query.filter_by(email=email).first()
        if record and (_utcnow() - record.created_at).total_seconds() < RESEND_SECONDS:
            return jsonify({"error": f"A code was just sent. Please wait {RESEND_SECONDS} seconds before asking again.",
                            "code": "cooldown"}), 429
    else:
        # The real password is only set when the emailed code is verified (see verify), so nobody who merely
        # typed this address into the sign-up form can choose the password of the account that gets verified.
        user = User(email=email, email_verified=False)
        user.set_password(secrets.token_urlsafe(32))
        db.session.add(user)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "An account with this email already exists. Sign in instead.", "code": "exists"}), 409
    delivery = _issue_code(email)
    if delivery == "failed":
        return jsonify({"error": "We could not send the verification email. Check the address and try again."}), 502
    return jsonify({"message": "Check your email for a 6-digit code", "verification_required": True,
                    "delivery": delivery}), 201


@auth_bp.post("/verify")
@limiter.limit(_limit("CODE_RATE_LIMIT"))
def verify():
    data = _body()
    email, code, password = data.get("email"), data.get("code"), data.get("password")
    if not isinstance(email, str) or not isinstance(code, str):
        return jsonify({"error": "Enter the 6-digit code"}), 400
    if not isinstance(password, str) or password_problems(password):
        return jsonify({"error": "Enter the password you chose for this account (it must meet the password rules)."}), 400
    email = email.strip().lower()
    user = User.query.filter_by(email=email).first()
    record = EmailCode.query.filter_by(email=email).first()
    if not user or not record:
        return jsonify({"error": "No code is waiting for this email. Send a new code."}), 400
    if record.expires_at < _utcnow():
        return jsonify({"error": "That code has expired. Send a new code."}), 400
    if record.attempts >= MAX_ATTEMPTS:
        return jsonify({"error": "Too many wrong attempts. Send a new code."}), 429
    record.attempts += 1
    if not hmac.compare_digest(record.code_hash, _hash(email, code.strip())):
        db.session.commit()
        return jsonify({"error": "That code is not correct."}), 400
    if not user.email_verified:
        user.set_password(password)  # chosen by the person who holds the mailbox, not at sign-up time
    user.email_verified = True
    db.session.delete(record)
    db.session.commit()
    return _login_response(user)


@auth_bp.post("/resend")
@limiter.limit(_limit("CODE_RATE_LIMIT"))
def resend():
    email = _body().get("email")
    email = email.strip().lower() if isinstance(email, str) else ""
    user = User.query.filter_by(email=email).first()
    if not user or user.email_verified:
        return jsonify({"error": "No verification is pending for this email."}), 400
    record = EmailCode.query.filter_by(email=email).first()
    if record and (_utcnow() - record.created_at).total_seconds() < RESEND_SECONDS:
        return jsonify({"error": f"Please wait {RESEND_SECONDS} seconds before asking for another code.",
                        "code": "cooldown"}), 429
    delivery = _issue_code(email)
    if delivery == "failed":
        return jsonify({"error": "We could not send the verification email. Try again later."}), 502
    return jsonify({"delivery": delivery}), 200


@auth_bp.post("/login")
@limiter.limit(_limit("LOGIN_RATE_LIMIT"))
def login():
    email, password, error = _credentials()
    if error:
        return jsonify({"error": error}), 400
    if not EMAIL.match(email):
        return jsonify({"error": "Enter a valid email address, like name@example.com"}), 400
    user = User.query.filter_by(email=email).first()
    if not user:
        return jsonify({"error": "No account found for this email. Create an account first.", "code": "no_account"}), 404

    now = _utcnow()
    if user.locked_until and user.locked_until > now:
        # Checked before the password, so a locked account cannot be probed for the right password.
        wait = max(int((user.locked_until - now).total_seconds()), 1)
        response = jsonify({"error": f"Too many wrong passwords. Try again in {-(-wait // 60)} minute(s).",
                            "code": "locked", "retry_after": wait})
        response.status_code = 429
        response.headers["Retry-After"] = str(wait)
        return response
    if not user.email_verified:
        return jsonify({"error": "Verify your email first. Enter the code we sent you.", "code": "unverified"}), 403
    if not user.check_password(password):
        user.failed_logins = (user.failed_logins or 0) + 1
        if user.failed_logins >= current_app.config["LOCKOUT_ATTEMPTS"]:
            user.locked_until = now + timedelta(minutes=current_app.config["LOCKOUT_MINUTES"])
            user.failed_logins = 0
        db.session.commit()
        return jsonify({"error": "Incorrect password. Try again."}), 401
    if user.failed_logins or user.locked_until:
        user.failed_logins, user.locked_until = 0, None
        db.session.commit()
    return _login_response(user)


@auth_bp.get("/me")
@jwt_required()
def me():
    user = db.session.get(User, int(get_jwt_identity()))
    if not user:
        return jsonify({"error": "Account not found"}), 401
    return jsonify({"email": user.email}), 200


@auth_bp.post("/logout")
def logout():
    response = jsonify({"message": "Signed out"})
    unset_jwt_cookies(response)
    return response, 200


@auth_bp.delete("/account")
@jwt_required()
@limiter.limit("5 per hour")
def delete_account():
    """Erase the account and everything stored with it (applications, resumes, phone numbers)."""
    password = _body().get("password")
    user = db.session.get(User, int(get_jwt_identity()))
    if not user:
        return jsonify({"error": "Account not found"}), 401
    if not isinstance(password, str) or not user.check_password(password):
        return jsonify({"error": "Incorrect password."}), 403
    Submission.query.filter_by(user_id=user.id).delete()
    Application.query.filter_by(user_id=user.id).delete()
    EmailCode.query.filter_by(email=user.email).delete()
    db.session.delete(user)
    db.session.commit()
    response = jsonify({"message": "Account deleted"})
    unset_jwt_cookies(response)
    return response, 200
