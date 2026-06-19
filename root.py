#!/usr/bin/env python
import sys   
import os   
 
# Add the current directory to path
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

# Import and run the app  
from backend.app import app 

if __name__ == '__main__': 
    app.run(host='0.0.0.0', port=8000, debug=False)