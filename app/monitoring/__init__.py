from flask import Blueprint

monitoring = Blueprint('monitoring', __name__)

from app.monitoring import routes
