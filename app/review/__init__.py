from flask import Blueprint

review = Blueprint('review', __name__)

from app.review import routes
