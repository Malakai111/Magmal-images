from flask import Blueprint, render_template, request, redirect, url_for, flash, session, jsonify
import os
import json
import time
import uuid
from werkzeug.utils import secure_filename

admin_bp = Blueprint('admin', __name__, template_folder='templates')

TRACKED_TEAMS_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'tracked_teams.json')

# Upload configuration
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'static', 'season_banners')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'png'}

# Ensure upload folder exists
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def save_season_banner(file) -> str:
    """Save uploaded banner image and return the URL path"""
    if file and allowed_file(file.filename):
        # Generate unique filename
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f"season_banner_{uuid.uuid4().hex}.{ext}"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        file.save(filepath)
        return f"/static/season_banners/{filename}"
    return None
 
 
def load_tracked_teams():
    if os.path.exists(TRACKED_TEAMS_FILE):
        with open(TRACKED_TEAMS_FILE, 'r') as f:
            return json.load(f)
    return [] 

# All season-related code and routes removed


@admin_bp.route('/api/season/info')
def api_season_info():
    """API endpoint to get current season info"""
    season_info = fetch_current_season_info()
    season_comp_id = f"season_{season_info.get('id', 'current')}"   
    existing_season = get_cached_comp_data(season_comp_id)
      
    return jsonify({
        'status': 'OK', 
        'season': {
            'name': season_info.get('name'),
            'start': season_info.get('start'),
            'end': season_info.get('end'),
            'id': season_info.get('id'),
            'has_competition': existing_season is not None,
            'comp_id': season_comp_id if existing_season else None
        }
    })