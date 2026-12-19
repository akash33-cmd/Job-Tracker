from datetime import date, timedelta
from urllib.parse import urlsplit
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_
from ..extensions import db
from ..models import Application, STATUSES
from ..timeutil import today as _today

apps_bp = Blueprint("applications", __name__)
STALE_DAYS = 7


def _clean(data, partial=False):
    out = {}
    for field in ("company", "role"):
        if field in data:
            value = data[field]
            if not isinstance(value, str) or not value.strip():
                return None, f"{field} must be a non-empty text"
            out[field] = value.strip()[:120]
        elif not partial:
            return None, f"{field} is required"
    if "status" in data:
        if not isinstance(data["status"], str) or data["status"] not in STATUSES:
            return None, "status must be one of: " + ", ".join(STATUSES)
        out["status"] = data["status"]
    if "applied_date" in data:
        try:
            if not isinstance(data["applied_date"], str):
                raise ValueError("date must be text")
            out["applied_date"] = date.fromisoformat(data["applied_date"])
        except (TypeError, ValueError):
            return None, "applied_date must look like 2026-12-20"
    for field in ("link", "notes"):
        if field in data:
            value = data[field]
            if value is not None and not isinstance(value, str):
                return None, f"{field} must be text"
            if field == "link" and value:
                value = value.strip()
                if len(value) > 1000:
                    return None, "link is too long"
                parsed = urlsplit(value)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    return None, "link must be a valid http or https URL"
            out[field] = (value or "").strip()
    return out, None


def _owned(app_id):
    # Filtering by user_id means users can never read or change each other's data.
    return Application.query.filter_by(id=app_id, user_id=int(get_jwt_identity())).first()


@apps_bp.get("")
@jwt_required()
def list_applications():
    uid = int(get_jwt_identity())
    query = Application.query.filter_by(user_id=uid)
    status = request.args.get("status", "")
    search = request.args.get("search", "").strip()
    if status:
        if status not in STATUSES:
            return jsonify({"error": "Unknown status filter"}), 400
        query = query.filter_by(status=status)
    if search:
        like = f"%{search}%"
        query = query.filter(or_(Application.company.ilike(like), Application.role.ilike(like)))

    columns = {"applied_date": Application.applied_date, "company": Application.company,
               "status": Application.status, "created_at": Application.created_at}
    sort = request.args.get("sort", "applied_date")
    if sort not in columns:
        return jsonify({"error": "Unsupported sort field"}), 400
    column = columns[sort]
    query = query.order_by(column.asc() if request.args.get("order") == "asc" else column.desc(), Application.id.desc())

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 10, type=int), 1), 100)
    result = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        "items": [a.to_dict() for a in result.items],
        "pagination": {"page": result.page, "per_page": result.per_page,
                       "total_items": result.total, "total_pages": result.pages},
    }), 200


@apps_bp.post("")
@jwt_required()
def create_application():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON"}), 400
    clean, error = _clean(data)
    if error:
        return jsonify({"error": error}), 400
    application = Application(user_id=int(get_jwt_identity()), **clean)
    db.session.add(application)
    db.session.commit()
    return jsonify({"application": application.to_dict()}), 201


@apps_bp.get("/<int:app_id>")
@jwt_required()
def get_application(app_id):
    application = _owned(app_id)
    if not application:
        return jsonify({"error": "Application not found"}), 404
    return jsonify({"application": application.to_dict()}), 200


@apps_bp.put("/<int:app_id>")
@jwt_required()
def update_application(app_id):
    application = _owned(app_id)
    if not application:
        return jsonify({"error": "Application not found"}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON"}), 400
    clean, error = _clean(data, partial=True)
    if error:
        return jsonify({"error": error}), 400
    for key, value in clean.items():
        setattr(application, key, value)
    db.session.commit()
    return jsonify({"application": application.to_dict()}), 200


@apps_bp.delete("/<int:app_id>")
@jwt_required()
def delete_application(app_id):
    application = _owned(app_id)
    if not application:
        return jsonify({"error": "Application not found"}), 404
    db.session.delete(application)
    db.session.commit()
    return jsonify({"message": "Application deleted"}), 200


@apps_bp.get("/stats")
@jwt_required()
def stats():
    rows = Application.query.filter_by(user_id=int(get_jwt_identity())).all()
    today = _today()
    by_status = {s: 0 for s in STATUSES}
    monday = today - timedelta(days=today.weekday())
    weeks = {monday - timedelta(weeks=i): 0 for i in range(7, -1, -1)}
    stale = []
    for row in rows:
        by_status[row.status] += 1
        week = row.applied_date - timedelta(days=row.applied_date.weekday())
        if week in weeks:
            weeks[week] += 1
        if row.status == "Applied" and (today - row.applied_date).days >= STALE_DAYS:
            stale.append({**row.to_dict(), "days_waiting": (today - row.applied_date).days})
    total = len(rows)
    responded = total - by_status["Applied"]
    stale.sort(key=lambda item: -item["days_waiting"])
    return jsonify({
        "total": total,
        "by_status": by_status,
        "response_rate": round(responded / total * 100, 1) if total else 0,
        "per_week": [{"week_start": w.isoformat(), "count": c} for w, c in weeks.items()],
        "follow_up": stale,
        "follow_up_after_days": STALE_DAYS,
    }), 200
