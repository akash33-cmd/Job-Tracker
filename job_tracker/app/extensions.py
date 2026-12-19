from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
jwt = JWTManager()
migrate = Migrate()
# Storage comes from RATELIMIT_STORAGE_URI (memory:// for one process, redis:// for several servers).
limiter = Limiter(key_func=get_remote_address, default_limits=["240 per minute"])
