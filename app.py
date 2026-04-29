from flask import Flask, render_template
import os

# For scheduling scrape_loots.py
import threading
import subprocess
import time
 
app = Flask(__name__)

@app.route('/')
def index(): 
    return render_template('index.html')
 
if __name__ == '__main__':

    def run_scraper_periodically():
        while True:
            try:
                print("[Scheduler] Running scrape_loots.py...")
                subprocess.run(["python", "scrape_loots.py"], check=True)
                print("[Scheduler] scrape_loots.py completed.")
            except Exception as e:
                print(f"[Scheduler] Error running scrape_loots.py: {e}")
            time.sleep(6 * 60 * 60)  # 6 hours

    # Start the scheduler in a daemon thread
    scheduler_thread = threading.Thread(target=run_scraper_periodically, daemon=True)
    scheduler_thread.start()

    app.run(debug=True)
 