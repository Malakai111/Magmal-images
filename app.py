from flask import Flask, render_template, request
import os

app = Flask(__name__)

@app.after_request
def add_cors_headers(response):
    """Add CORS headers to animation asset files for cross-origin loading."""
    if request.path.startswith('/static/images/cars/anim/'):
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return response

@app.route('/')
def index(): 
    return render_template('index.html')
 
if __name__ == '__main__':
    app.run(debug=True, host='127.0.0.1', port=5000)
 