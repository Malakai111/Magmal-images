import sys
import os
import threading
import time
import schedule

# Ensure scrape_loots is importable
SCRAPE_LOOTS_PATH = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.append(SCRAPE_LOOTS_PATH)
import scrape_loots

def run_scrape_loots_daily():
    def job():
        try:
            scrape_loots.main()
        except Exception as e:
            print(f"[scrape_loots] Error: {e}")
    schedule.every().day.at("03:00").do(job)
    # Run once at startup
    job()
    while True:
        schedule.run_pending()
        time.sleep(60)
