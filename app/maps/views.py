from flask import render_template, request
from . import bp

@bp.route("/")
def index():
    origin = request.args.get("origin", "")
    destination = request.args.get("destination", "")
    return render_template("maps.html", origin=origin, destination=destination)