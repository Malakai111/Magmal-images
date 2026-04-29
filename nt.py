import pycurl
from io import BytesIO

def fetch_with_pycurl(username):
    # Create buffer to store response
    buffer = BytesIO()
    
    # Setup curl
    curl = pycurl.Curl()
    curl.setopt(curl.URL, f'view-source:https://www.nitrotype.com/racer/{username}')
    curl.setopt(curl.WRITEDATA, buffer)
    curl.setopt(curl.FOLLOWLOCATION, True)  # -L flag
    
    # Add browser headers to avoid blocking
    curl.setopt(curl.USERAGENT, 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36')
    curl.setopt(curl.HTTPHEADER, [
        'Accept: text/html,application/xhtml+xml',
        'Accept-Language: en-US,en;q=0.9'
    ])
    
    # Optional: Show verbose output (like curl -v)
    # curl.setopt(curl.VERBOSE, True)
    
    try:
        # Perform the request
        curl.perform()
        
        # Get response
        body = buffer.getvalue().decode('utf-8')
        
        # Check HTTP status
        status = curl.getinfo(pycurl.RESPONSE_CODE)
        print(f"Status Code: {status}")
        
        # Print first 1000 characters or search for content
        print("\n📊 Raw HTML (first 1000 chars):")
        print("=" * 50)
        print(body[:1000])
        
        # Search for specific patterns
        if 'Loading...' in body:
            print("\n⚠️ Page is still loading (JavaScript required!)")
        elif 'AVG WPM' in body:
            print("\n✅ Found stats in HTML!")
            
        return body
        
    except pycurl.error as e:
        print(f"❌ Curl error: {e}")
        return None
    finally:
        curl.close()

# Run it
fetch_with_pycurl('tranq_')