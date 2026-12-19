import io
import re
from flask import Blueprint, current_app, jsonify, request, send_file
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename
from ..extensions import db, limiter
from ..models import Application, Job, Submission, User
from ..services import adzuna, greenhouse, mailer

MAX_RESUME = 2 * 1024 * 1024

jobs_bp = Blueprint("jobs", __name__)


def _live(items):
    """Jobs from Adzuna or Greenhouse are finished on the employer's site, never through our own form."""
    return [{**item, "direct_apply": False} for item in items]


@jobs_bp.get("")
def list_jobs():
    what = request.args.get("what", "").strip()[:100]
    where = request.args.get("where", "").strip()[:100]
    job_type = request.args.get("type", "").strip()
    page = max(request.args.get("page", 1, type=int), 1)
    per_page = min(max(request.args.get("per_page", 8, type=int), 1), 20)

    notice = None
    ttl = current_app.config.get("CACHE_SECONDS", 600)
    boards = current_app.config.get("GREENHOUSE_BOARDS") or []
    app_id = current_app.config.get("ADZUNA_APP_ID")
    app_key = current_app.config.get("ADZUNA_APP_KEY")
    if app_id and app_key:
        try:
            items, total, pages = adzuna.search(app_id, app_key, current_app.config.get("ADZUNA_COUNTRY", "in"),
                                                what, where, job_type, page, per_page, ttl)
            return jsonify({"source": "adzuna", "items": _live(items), "pagination": {
                "page": page, "per_page": per_page, "total_items": total, "total_pages": pages}}), 200
        except adzuna.AdzunaError:
            notice = "Live job search is not available right now."
    elif boards:
        try:
            items, total, pages = greenhouse.search(boards, what, where, job_type, page, per_page, ttl)
            return jsonify({"source": "boards", "items": _live(items), "pagination": {
                "page": page, "per_page": per_page, "total_items": total, "total_pages": pages}}), 200
        except greenhouse.BoardError:
            notice = "Live job boards are not available right now."

    query = Job.query
    if what:
        like = f"%{what}%"
        query = query.filter(or_(Job.title.ilike(like), Job.company.ilike(like), Job.tags.ilike(like)))
    if where:
        query = query.filter(Job.location.ilike(f"%{where}%"))
    if job_type:
        query = query.filter_by(job_type=job_type)
    query = query.order_by(Job.posted_date.desc(), Job.id.asc())
    result = query.paginate(page=page, per_page=per_page, error_out=False)
    items = [{**job.to_dict(), "apply_url": "", "direct_apply": True} for job in result.items]
    return jsonify({"source": "sample", "notice": notice, "items": items, "pagination": {
        "page": result.page, "per_page": result.per_page,
        "total_items": result.total, "total_pages": result.pages}}), 200



def _skill_terms(value):
    """Normalize a short skills/profile text into useful matching terms."""
    if isinstance(value, list):
        raw = ",".join(str(item) for item in value[:40])
    elif isinstance(value, str):
        raw = value[:2000]
    else:
        return []
    stop = {"and", "the", "for", "with", "from", "that", "this", "have", "has", "are", "was", "will", "your", "you", "our", "their", "using", "used", "into", "about", "work", "worked", "experience"}
    terms = []
    for item in re.split(r"[,;\n|]+", raw):
        term = re.sub(r"[^a-zA-Z0-9+#. ]", " ", item).strip().lower()
        term = re.sub(r"\s+", " ", term)
        if 1 < len(term) <= 40 and term not in stop and term not in terms:
            terms.append(term)
        if len(terms) >= 30:
            break
    return terms


def _rank(jobs, skills):
    """Score job dicts by whole-word skill overlap ("java" does not match "javascript")."""
    patterns = {skill: re.compile(r"(?<![a-z0-9])" + re.escape(skill) + r"(?![a-z0-9])") for skill in skills}
    ranked = []
    for job in jobs:
        searchable = " ".join([job["title"], job["company"], " ".join(job["tags"]), job["description"]]).lower()
        matched = [skill for skill in skills if patterns[skill].search(searchable)]
        if not matched:
            continue
        ranked.append({**job, "match_score": round(100 * len(matched) / len(skills)), "matched_skills": matched,
                       "missing_skills": [skill for skill in skills if skill not in matched]})
    ranked.sort(key=lambda item: (item["match_score"], -item["days_ago"]), reverse=True)
    return ranked


def _match_pool(skills):
    """Jobs to match against: the live source when one is configured, otherwise the local catalogue."""
    cfg = current_app.config
    ttl = cfg.get("CACHE_SECONDS", 600)
    if cfg.get("ADZUNA_APP_ID") and cfg.get("ADZUNA_APP_KEY"):
        try:
            items, _, _ = adzuna.search(cfg["ADZUNA_APP_ID"], cfg["ADZUNA_APP_KEY"], cfg.get("ADZUNA_COUNTRY", "in"),
                                        "", "", "", 1, 20, ttl, what_or=" ".join(skills[:6]))
            return "adzuna", _live(items), None
        except adzuna.AdzunaError:
            notice = "Live job search is not available right now, so only sample jobs were checked."
    elif cfg.get("GREENHOUSE_BOARDS"):
        try:
            return "boards", _live(greenhouse.all_jobs(cfg["GREENHOUSE_BOARDS"], ttl)), None
        except greenhouse.BoardError:
            notice = "Live job boards are not available right now, so only sample jobs were checked."
    else:
        notice = None
    jobs = Job.query.order_by(Job.posted_date.desc(), Job.id.asc()).limit(500).all()
    return "sample", [{**j.to_dict(), "apply_url": "", "direct_apply": True} for j in jobs], notice


@jobs_bp.post("/match")
def match_jobs():
    """Explainable skills-to-job matching (keyword overlap, not an AI model)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "Request body must be valid JSON"}), 400
    skills = _skill_terms(data.get("skills", ""))
    if not skills:
        return jsonify({"error": "Enter at least one skill, such as Python, SQL or communication"}), 400
    source, pool, notice = _match_pool(skills)
    ranked = _rank(pool, skills)
    note = "Matches are based on keyword overlap in the job listings, not an AI assessment."
    return jsonify({"source": source, "skills_checked": skills, "items": ranked[:20], "total_matches": len(ranked),
                    "notice": (notice + " " if notice else "") + note}), 200


@jobs_bp.post("/<int:job_id>/apply")
@jwt_required()
@limiter.limit(lambda: current_app.config["APPLY_RATE_LIMIT"])
def apply(job_id):
    job = db.session.get(Job, job_id)
    if not job:
        return jsonify({"error": "Job not found"}), 404
    uid = int(get_jwt_identity())
    if Submission.query.filter_by(user_id=uid, job_id=job_id).first():
        return jsonify({"error": "You have already applied to this job."}), 409

    name = request.form.get("full_name", "").strip()
    phone = request.form.get("phone", "").strip()
    cover = request.form.get("cover_letter", "").strip()
    digits = re.sub(r"[\s\-+()]", "", phone)
    if not 2 <= len(name) <= 80 or any(ord(c) < 32 for c in name):
        return jsonify({"error": "Enter your full name"}), 400
    if not (digits.isdigit() and 10 <= len(digits) <= 15):
        return jsonify({"error": "Enter a valid phone number, for example 9876543210"}), 400
    if len(cover) > 2000:
        return jsonify({"error": "Cover note must be 2000 characters or fewer"}), 400
    resume = request.files.get("resume")
    if not resume:
        return jsonify({"error": "Attach your resume as a PDF"}), 400
    content = resume.read(MAX_RESUME + 1)
    if len(content) > MAX_RESUME:
        return jsonify({"error": "Resume must be 2 MB or smaller"}), 400
    if not content.startswith(b"%PDF"):
        return jsonify({"error": "Resume must be a PDF file"}), 400

    resume_name = secure_filename(resume.filename or "") or "resume.pdf"
    if not resume_name.lower().endswith(".pdf"):
        resume_name += ".pdf"

    # Save first, email second: the unique (user, job) index makes a double-click or second tab fail here,
    # before anything is emailed, instead of sending the company two copies.
    user = db.session.get(User, uid)
    application = Application(user_id=uid, company=job.company, role=job.title,
                              status="Applied", notes="Applied through JobTracker")
    db.session.add(application)
    db.session.flush()
    submission = Submission(user_id=uid, job_id=job_id, application_id=application.id, full_name=name,
                            phone=phone, cover_letter=cover, resume_name=resume_name,
                            resume_data=content, email_status="pending")
    db.session.add(submission)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"error": "You have already applied to this job."}), 409

    status = mailer.send_application(current_app.config, job, user.email,
                                     {"full_name": name, "phone": phone, "cover_letter": cover},
                                     content, resume_name)
    submission.email_status = status
    db.session.commit()
    return jsonify({"message": "Application submitted", "email_status": status,
                    "application": application.to_dict()}), 201


@jobs_bp.get("/submissions/<int:submission_id>/resume")
@jwt_required()
def download_resume(submission_id):
    # Filtering by user_id means nobody can download someone else's resume.
    submission = Submission.query.filter_by(id=submission_id, user_id=int(get_jwt_identity())).first()
    if not submission:
        return jsonify({"error": "Resume not found"}), 404
    return send_file(io.BytesIO(submission.resume_data), mimetype="application/pdf",
                     as_attachment=True, download_name=submission.resume_name)
