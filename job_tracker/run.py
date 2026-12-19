import sys
from app import create_app

app = create_app()

if __name__ == "__main__":
    # Local convenience: bring the schema up to date and load sample jobs, then start the dev server.
    # In Docker and production the entrypoint runs `flask db upgrade` and `flask seed` instead.
    from flask_migrate import upgrade
    from app.seed import seed_jobs
    with app.app_context():
        upgrade()
        if app.config["SEED_SAMPLE_JOBS"]:
            seed_jobs()
    app.run(host="127.0.0.1", port=5000, debug="--no-debug" not in sys.argv)
