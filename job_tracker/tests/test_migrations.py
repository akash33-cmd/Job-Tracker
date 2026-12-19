import os
import tempfile

from flask_migrate import downgrade, upgrade
from sqlalchemy import inspect

from conftest import TestConfig
from app import create_app
from app.extensions import db


def test_migrations_build_exactly_the_schema_the_models_expect():
    path = os.path.join(tempfile.mkdtemp(), "m.db")

    class FileDb(TestConfig):
        SQLALCHEMY_DATABASE_URI = "sqlite:///" + path

    app = create_app(FileDb)
    with app.app_context():
        upgrade()
        inspector = inspect(db.engine)
        for name, table in db.metadata.tables.items():
            assert name in inspector.get_table_names(), name
            migrated = {c["name"] for c in inspector.get_columns(name)}
            assert migrated == {c.name for c in table.columns}, name
        downgrade(revision="base")
        assert set(inspect(db.engine).get_table_names()) <= {"alembic_version"}
