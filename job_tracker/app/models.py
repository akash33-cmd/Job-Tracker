from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.orm import deferred
from .extensions import db
from .timeutil import today

STATUSES = ("Applied", "Interview", "Offer", "Rejected")


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    email_verified = db.Column(db.Boolean, nullable=False, default=False)
    failed_logins = db.Column(db.Integer, nullable=False, default=0, server_default="0")
    locked_until = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Application(db.Model):
    __tablename__ = "applications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    company = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(120), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="Applied", index=True)
    applied_date = db.Column(db.Date, nullable=False, default=today)
    link = db.Column(db.String(1000), default="")
    notes = db.Column(db.Text, default="")
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    # Deleting an application also deletes the resume and phone number stored with it.
    submission = db.relationship("Submission", back_populates="application", uselist=False, lazy="joined",
                                 cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "resume_id": self.submission.id if self.submission else None,
            "company": self.company,
            "role": self.role,
            "status": self.status,
            "applied_date": self.applied_date.isoformat(),
            "link": self.link or "",
            "notes": self.notes or "",
        }


class Job(db.Model):
    __tablename__ = "jobs"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    company = db.Column(db.String(120), nullable=False)
    location = db.Column(db.String(80), nullable=False)
    job_type = db.Column(db.String(20), nullable=False)
    salary = db.Column(db.String(60), default="")
    tags = db.Column(db.String(200), default="")
    description = db.Column(db.Text, default="")
    posted_date = db.Column(db.Date, nullable=False, default=today)

    def to_dict(self):
        return {
            "id": self.id, "title": self.title, "company": self.company,
            "location": self.location, "job_type": self.job_type, "salary": self.salary,
            "tags": [t.strip() for t in (self.tags or "").split(",") if t.strip()],
            "description": self.description,
            "days_ago": max((today() - self.posted_date).days, 0),
        }


class Submission(db.Model):
    """What a candidate sent when applying directly to a company through the app."""
    __tablename__ = "submissions"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    job_id = db.Column(db.Integer, db.ForeignKey("jobs.id"), nullable=False)
    application_id = db.Column(db.Integer, db.ForeignKey("applications.id"))
    full_name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    cover_letter = db.Column(db.Text, default="")
    resume_name = db.Column(db.String(120), nullable=False)
    # The PDF lives in the database (max 2 MB), so it survives restarts and works with many servers.
    # deferred: list and stats queries must not drag every PDF (up to 2 MB each) out of the database.
    resume_data = deferred(db.Column(db.LargeBinary, nullable=False))
    email_status = db.Column(db.String(20), default="not_configured")
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    application = db.relationship("Application", back_populates="submission")
    __table_args__ = (db.Index("uq_submissions_user_job", "user_id", "job_id", unique=True),)


class EmailCode(db.Model):
    """One pending email-verification code per address (stored as a hash)."""
    __tablename__ = "email_codes"
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    code_hash = db.Column(db.String(64), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=_utcnow)
