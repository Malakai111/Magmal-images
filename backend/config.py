import os

# ============= APPLICATION CONFIGURATION =============
SECRET_KEY = os.getenv('SECRET_KEY', 'your_secret_key_here')
DEBUG = os.getenv('DEBUG', 'false').lower() == 'true'
HOST = os.getenv('HOST', '0.0.0.0')
PORT = int(os.getenv('PORT', 8000))

# ============= TRACKER CONFIGURATION =============
CHECK_INTERVAL = 600  # 10 minutes in seconds
START_MINUTE_OFFSET = 1  # Start at x:01
DB_FILE = 'team_data.json'
TIMEZONE = "America/Chicago"

# ============= COMPETITION CONFIGURATION =============
COMPETITIONS_FILE = 'competitions.json'
COMPETITION_SNAPSHOT_INTERVAL = 60  # seconds
MAX_DESCRIPTION_LENGTH = 256
MIN_DURATION_HOURS = 1
MAX_DURATION_HOURS = 720  # 30 days

# ============= FILE PATHS =============
# All data files will be stored in the backend directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, DB_FILE)
COMPETITIONS_PATH = os.path.join(BASE_DIR, COMPETITIONS_FILE)