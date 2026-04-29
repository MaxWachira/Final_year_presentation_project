from flask import Blueprint, render_template, url_for, abort
from flask_login import login_required, current_user
import logging

logger = logging.getLogger(__name__)

bp = Blueprint("upload_views", __name__, url_prefix="/upload")

@bp.route("/", methods=["GET"])
@login_required
def upload_page():
    if current_user.role != 'admin':
        abort(403)
    full_url = url_for("upload_api.check_upload_status", item_id=0)
    status_endpoint_base = full_url.rsplit('/', 1)[0]
    
    return render_template(
        "upload.html",
        upload_endpoint=url_for("upload_api.upload_file"),
        status_endpoint_base=status_endpoint_base,
        admin_stats_endpoint=url_for("upload_api.admin_stats")
    )