import os
import click
from sqlalchemy import text
from flask import Flask, jsonify, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix
from .config import Config, check_production
from .extensions import db, jwt, limiter, migrate
from .services import cache

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    check_production(app.config)
    if app.config.get("PROXY_HOPS"):
        hops = app.config["PROXY_HOPS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=hops, x_proto=hops, x_host=hops)

    db.init_app(app)
    jwt.init_app(app)
    limiter.init_app(app)
    # The schema is managed by Alembic migrations (flask db upgrade), never created implicitly.
    migrate.init_app(app, db, directory=os.path.join(os.path.dirname(app.root_path), "migrations"))
    cache.init_cache(app.config.get("REDIS_URL", ""))

    from . import models  # noqa: F401  (registers the tables with SQLAlchemy)
    from .routes.auth import auth_bp
    from .routes.applications import apps_bp
    from .routes.jobs import jobs_bp
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(apps_bp, url_prefix="/api/applications")
    app.register_blueprint(jobs_bp, url_prefix="/api/jobs")

    @app.cli.command("seed")
    def seed_command():
        """Load the sample jobs (only if the jobs table is empty)."""
        from .seed import seed_jobs
        if not app.config.get("SEED_SAMPLE_JOBS"):
            click.echo("Sample jobs are off (SEED_SAMPLE_JOBS is not true); nothing seeded.")
            return
        click.echo(f"Seeded {seed_jobs()} sample jobs.")

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Content-Security-Policy", CSP)
        if app.config.get("JWT_COOKIE_SECURE"):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if response.mimetype == "application/json":
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.get("/")
    def index():
        return send_from_directory(os.path.join(app.root_path, "static"), "index.html")

    @app.get("/health")
    def health():
        return jsonify({"status": "running"}), 200

    @app.get("/ready")
    def ready():
        """Readiness probe: also checks that the database answers."""
        try:
            db.session.execute(text("SELECT 1"))
        except Exception:
            return jsonify({"status": "database unavailable"}), 503
        return jsonify({"status": "ready"}), 200

    @app.errorhandler(404)
    def not_found(_e):
        return jsonify({"error": "Resource not found"}), 404

    @app.errorhandler(413)
    def too_large(_e):
        return jsonify({"error": "File is too large. Resume must be 2 MB or smaller."}), 413

    @app.errorhandler(405)
    def not_allowed(_e):
        return jsonify({"error": "Method not allowed"}), 405

    @app.errorhandler(500)
    def server_error(_e):
        return jsonify({"error": "Something went wrong on our side. Please try again."}), 500

    @app.errorhandler(429)
    def too_many(_e):
        return jsonify({"error": "Too many requests. Please wait a moment and try again.", "code": "rate_limited"}), 429

    return app
