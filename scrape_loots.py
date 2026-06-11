def ensure_car_image(car_id: int):
    """Ensure the car image exists locally, download if missing."""
    existing_files = get_existing_car_files()
    car_id_str = str(car_id) 
    # Check for both png and webp
    png_path = f"static/images/cars/{car_id_str}.png"
    webp_path = f"static/images/cars/{car_id_str}.webp"
    if car_id_str not in existing_files['base'] and not (os.path.exists(png_path) or os.path.exists(webp_path)):
        print_info(f"Car image for ID {car_id} missing, triggering download...")
        cars_data, _ = scrape_data()
        if cars_data: 
            car_array = cars_data[1] if isinstance(cars_data, list) and len(cars_data) == 2 else cars_data
            for car in car_array:
                if car['id'] == car_id:
                    large_src = car['options']['largeSrc']
                    extension = 'webp' if large_src.lower().endswith('.webp') else 'png'
                    image_url = f"https://www.nitrotype.com/cars/{large_src}"
                    filename = f"static/images/cars/{car_id}.{extension}"
                    download_file_parallel((image_url, filename, f"{car['name']} (ID: {car_id})"))
                    print_success(f"Downloaded car image for ID {car_id}")
                    return True
        print_error(f"Could not find car data for ID {car_id}")
        return False
    else:
        print_info(f"Car image for ID {car_id} already exists.")
        return True
    
import json
import re
import os
import subprocess
import shutil
import concurrent.futures
from typing import Optional, Dict, Any, Tuple, List
import time

# Enhanced color codes for terminal output
class Colors:
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    WHITE = '\033[97m'
    RESET = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    GRAY = '\033[90m'
    BG_BLUE = '\033[44m'
    BG_GREEN = '\033[42m'
    BG_YELLOW = '\033[43m'
    BG_MAGENTA = '\033[45m'

def print_header(text: str):
    """Print a header with colored background"""
    print(f"\n{Colors.BG_BLUE}{Colors.BOLD}{Colors.WHITE}{'═' * 60}{Colors.RESET}")
    print(f"{Colors.BG_BLUE}{Colors.BOLD}{Colors.WHITE}  {text}{Colors.RESET}")
    print(f"{Colors.BG_BLUE}{Colors.BOLD}{Colors.WHITE}{'═' * 60}{Colors.RESET}\n")

def print_success(message: str, prefix: str = "✓"):
    print(f"{Colors.GREEN}{Colors.BOLD}{prefix} {message}{Colors.RESET}")

def print_error(message: str, prefix: str = "✗"):
    print(f"{Colors.RED}{Colors.BOLD}{prefix} {message}{Colors.RESET}")

def print_warning(message: str, prefix: str = "⚠"):
    print(f"{Colors.YELLOW}{Colors.BOLD}{prefix} {message}{Colors.RESET}")

def print_info(message: str, prefix: str = "ℹ"):
    print(f"{Colors.CYAN}{prefix} {message}{Colors.RESET}")

def print_step(message: str, prefix: str = "→"):
    print(f"{Colors.BOLD}{Colors.BLUE}{prefix} {message}{Colors.RESET}")

def print_progress(current: int, total: int, message: str = ""):
    """Print a progress bar"""
    bar_length = 40
    percent = current / total
    filled_length = int(bar_length * percent)
    bar = f"{Colors.GREEN}{'█' * filled_length}{Colors.GRAY}{'░' * (bar_length - filled_length)}{Colors.RESET}"
    percentage = f"{percent*100:.1f}%"
    
    # Clear line and print progress
    print(f"\r{Colors.BOLD}[{bar}] {percentage} ({current}/{total}) {message}", end="")
    if current == total:
        print()  # New line when complete

def run_curl(url: str, insecure: bool = False, timeout: int = 30) -> Optional[str]:
    """Execute curl command and return response with optimized settings"""
    try:
        cmd = ['curl', '-s', '--max-time', str(timeout), '--connect-timeout', '10', url]
        if insecure:
            cmd.append('-k')
            print_warning("Using insecure connection (SSL verification disabled)")
        
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )
        return result.stdout
    except subprocess.CalledProcessError as e:
        print_error(f"Failed to fetch {url}")
        
        # Common curl error codes
        error_codes = {
            6: "Could not resolve host",
            7: "Failed to connect to host",
            28: "Operation timeout",
            35: "SSL connect error",
            60: "SSL certificate problem",
        }
        
        if e.returncode in error_codes:
            print_warning(f"Network Issue: {error_codes[e.returncode]}")
            if e.returncode in [35, 60] and not insecure:
                print_info("Retrying with SSL verification disabled...")
                return run_curl(url, insecure=True, timeout=timeout)
        
        return None
    except FileNotFoundError:
        print_error("curl command not found. Please install curl.")
        return None

def download_file_parallel(args: Tuple[str, str, str]) -> Tuple[bool, str, str]:
    """Download a single file with curl (for parallel execution)"""
    url, filename, item_name = args
    try:
        # Use optimized curl options for faster downloads
        result = subprocess.run(
            [
                'curl', '-s', '-f', '-k', '-o', filename, url,
                '--max-time', '30',
                '--connect-timeout', '10',
                '--retry', '2',
                '--compressed'  # Request compressed content
            ],
            capture_output=True,
            check=True
        )
        if os.path.exists(filename) and os.path.getsize(filename) > 0:
            return True, filename, item_name
        else:
            # Clean up empty file
            if os.path.exists(filename):
                os.remove(filename)
            return False, filename, item_name
    except subprocess.CalledProcessError:
        # Clean up failed download file if it exists
        if os.path.exists(filename):
            os.remove(filename)
        return False, filename, item_name

def scrape_data() -> Tuple[Optional[Dict], Optional[Dict]]:
    """Scrape both car and loot data from the bootstrap.js file"""
    url = "https://www.nitrotype.com/index/d8dad03537419610ef21782a075dde2d94c465c61266-1266/bootstrap.js"
    
    print_step("Fetching data from NitroType...", "🌐")
    
    start_time = time.time()
    content = run_curl(url)
    fetch_time = time.time() - start_time
    
    if not content:
        print_error("Failed to fetch data from the server")
        return None, None
    
    print_success(f"Data fetched in {fetch_time:.2f} seconds")
    
    # Extract CARS data
    cars_data = None
    cars_pattern = r'\["CARS",\[(.*?)\]\]'
    cars_match = re.search(cars_pattern, content, re.DOTALL)
    
    if cars_match:
        try:
            cars_json_str = f'["CARS",[{cars_match.group(1)}]]'
            cars_data = json.loads(cars_json_str)
            print_success(f"Successfully extracted {len(cars_data[1])} cars")
        except json.JSONDecodeError as e:
            print_error(f"Failed to parse CARS JSON: {e}")
            cars_data = None
    
    # Extract LOOT data
    loot_data = None
    loot_pattern = r'\["LOOT",\[(.*?)\]\]'
    loot_match = re.search(loot_pattern, content, re.DOTALL)
    
    if loot_match:
        try:
            loot_json_str = f'["LOOT",[{loot_match.group(1)}]]'
            loot_data = json.loads(loot_json_str)
            print_success(f"Successfully extracted {len(loot_data[1])} loot items")
        except json.JSONDecodeError as e:
            print_error(f"Failed to parse LOOT JSON: {e}")
            loot_data = None
    
    return cars_data, loot_data

def get_existing_car_files() -> Dict[str, List[str]]:
    """Get all existing car files and their variations"""
    existing_files = {
        'base': set(),  # Base car images
        'hue': set()    # Hue variations
    }
    
    # Check for base car directory
    base_dir = 'static/images/cars'
    if os.path.exists(base_dir):
        for file in os.listdir(base_dir):
            if file.endswith(('.png', '.webp')) and not file.startswith('.'):
                # Remove extension to get car_id
                car_id = os.path.splitext(file)[0]
                existing_files['base'].add(car_id)
    
    # Check for painted/hue variations directory
    painted_dir = 'static/images/cars/painted'
    if os.path.exists(painted_dir):
        for file in os.listdir(painted_dir):
            if file.endswith(('.png', '.webp')) and not file.startswith('.'):
                # Files are named like "carID_hueAngle.extension"
                parts = os.path.splitext(file)[0].split('_')
                if len(parts) >= 2:
                    existing_files['hue'].add(file)
    
    return existing_files

def get_existing_loot_files() -> Dict[str, str]:
    """Get all existing loot files"""
    existing_files = {}
    
    loot_dir = 'static/images/loot'
    if os.path.exists(loot_dir):
        for file in os.listdir(loot_dir):
            if file.endswith(('.png', '.webp', '.jpg', '.jpeg', '.gif')) and not file.startswith('.'):
                # Remove extension to get loot_id
                loot_id = os.path.splitext(file)[0]
                existing_files[loot_id] = file
    
    return existing_files

def download_car_images_parallel(cars_data: Dict, max_workers: int = 10) -> int:
    """Download only missing car images in parallel"""
    if not cars_data:
        return 0
        
    # Create cars directory if it doesn't exist
    if not os.path.exists('static/images/cars'):
        os.makedirs('static/images/cars')
        print_info("Created 'static/images/cars' directory")
    
    print_header("🚗 DOWNLOADING MISSING CAR IMAGES")
    
    # Get existing files
    existing_files = get_existing_car_files()
    print_info(f"Found {len(existing_files['base'])} existing car images")
    
    # Extract the actual car array
    car_array = cars_data[1] if isinstance(cars_data, list) and len(cars_data) == 2 else cars_data
    
    # Prepare download tasks for missing files only
    download_tasks = []
    missing_cars = []
    
    for car in car_array:
        car_id = car['id']
        car_name = car['name']
        large_src = car['options']['largeSrc']
        
        # Check if this car already exists
        if car_id not in existing_files['base']:
            # Construct the full URL
            image_url = f"https://www.nitrotype.com/cars/{large_src}"
            
            # Choose file extension
            extension = 'webp' if large_src.lower().endswith('.webp') else 'png'
            filename = f"static/images/cars/{car_id}.{extension}"
            
            download_tasks.append((image_url, filename, f"{car_name} (ID: {car_id})"))
            missing_cars.append(car_id)
    
    total_missing = len(download_tasks)
    
    if total_missing == 0:
        print_success("All car images are already downloaded!", "✅")
        return 0
    
    print_step(f"Found {total_missing} missing car images to download", "🔍")
    print_step(f"Starting parallel download with {max_workers} workers...")
    
    # Download in parallel
    downloaded_count = 0
    failed_downloads = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_task = {executor.submit(download_file_parallel, task): task for task in download_tasks}
        
        # Process results as they complete
        for i, future in enumerate(concurrent.futures.as_completed(future_to_task), 1):
            success, filename, item_name = future.result()
            
            # Update progress
            print_progress(i, total_missing, "Downloading missing cars...")
            
            if success:
                downloaded_count += 1
            else:
                failed_downloads.append(item_name)
    
    # Download summary
    print("\n" + "="*50)
    if downloaded_count == total_missing:
        print_success(f"All {downloaded_count} missing car images downloaded successfully!", "✅")
    else:
        print_warning(f"Downloaded {downloaded_count}/{total_missing} missing car images", "⚠️")
        if failed_downloads:
            print_error(f"Failed downloads ({len(failed_downloads)}):")
            for failed in failed_downloads[:5]:  # Show only first 5 failures
                print_error(f"  - {failed}")
            if len(failed_downloads) > 5:
                print_error(f"  ... and {len(failed_downloads) - 5} more")
    
    return downloaded_count

def download_car_hue_variations_parallel(cars_data: Dict, max_workers: int = 20) -> int:
    """Download only missing hue variations in parallel"""
    if not cars_data:
        return 0
        
    # Create cars/painted directory if it doesn't exist
    os.makedirs('static/images/cars/painted', exist_ok=True)
    
    print_header("🎨 DOWNLOADING MISSING HUE VARIATIONS")
    
    # Get existing files
    existing_files = get_existing_car_files()
    print_info(f"Found {len(existing_files['hue'])} existing hue variations")
    
    # Extract the actual car array
    car_array = cars_data[1] if isinstance(cars_data, list) and len(cars_data) == 2 else cars_data
    
    # Hue angles: 0, 20, 40, 60, 80, 100, 120, 140, 160, 180, 200, 220, 240, 260, 280, 300, 320, 340
    hue_angles = list(range(0, 341, 20))
    
    # Prepare download tasks for missing files only
    download_tasks = []
    missing_variations = []
    
    for car in car_array:
        car_id = car['id']
        car_name = car['name']
        large_src = car['options']['largeSrc']
        
        # Get base filename without extension
        base_filename = os.path.splitext(large_src)[0]
        extension = 'webp' if large_src.lower().endswith('.webp') else 'png'
        
        for hue_angle in hue_angles:
            # Check if this variation already exists
            expected_filename = f"{car_id}_{hue_angle}.{extension}"
            if expected_filename not in existing_files['hue']:
                # Construct the painted car URL
                painted_filename = f"{base_filename}_{hue_angle}.{extension}"
                image_url = f"https://www.nitrotype.com/cars/painted/{painted_filename}"
                filename = f"static/images/cars/painted/{car_id}_{hue_angle}.{extension}"
                
                download_tasks.append((image_url, filename, f"{car_name} hue {hue_angle}°"))
                missing_variations.append(expected_filename)
    
    total_missing = len(download_tasks)
    
    if total_missing == 0:
        print_success("All hue variations are already downloaded!", "✅")
        return 0
    
    print_step(f"Found {total_missing} missing hue variations to download", "🔍")
    print_step(f"Starting parallel download with {max_workers} workers...")
    
    # Download in parallel with progress updates
    downloaded_count = 0
    failed_downloads = []
    
    # Split into batches to show progress
    batch_size = 100
    num_batches = (len(download_tasks) + batch_size - 1) // batch_size
    
    print_info(f"Downloading {total_missing} missing files in {num_batches} batches...")
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        for batch_num in range(num_batches):
            start_idx = batch_num * batch_size
            end_idx = min(start_idx + batch_size, len(download_tasks))
            batch_tasks = download_tasks[start_idx:end_idx]
            
            # Submit batch tasks
            future_to_task = {executor.submit(download_file_parallel, task): task for task in batch_tasks}
            
            # Process batch results
            for future in concurrent.futures.as_completed(future_to_task):
                success, filename, item_name = future.result()
                
                if success:
                    downloaded_count += 1
                else:
                    failed_downloads.append(item_name)
                
                # Update progress
                print_progress(downloaded_count, total_missing, "Downloading missing hue variations...")
    
    # Download summary
    print("\n" + "="*50)
    if downloaded_count == total_missing:
        print_success(f"All {downloaded_count} missing hue variations downloaded successfully!", "✅")
    else:
        print_warning(f"Downloaded {downloaded_count}/{total_missing} missing hue variations", "⚠️")
        if failed_downloads:
            print_error(f"Failed downloads ({len(failed_downloads)}):")
            for failed in failed_downloads[:5]:
                print_error(f"  - {failed}")
            if len(failed_downloads) > 5:
                print_error(f"  ... and {len(failed_downloads) - 5} more")
    
    return downloaded_count

def download_loot_images_parallel(loot_data: Dict, max_workers: int = 10) -> int:
    """Download only missing loot images in parallel"""
    if not loot_data:
        return 0
        
    # Create loot directory if it doesn't exist
    os.makedirs('static/images/loot', exist_ok=True)
    
    print_header("🎁 DOWNLOADING MISSING LOOT IMAGES")
    
    # Get existing files
    existing_files = get_existing_loot_files()
    print_info(f"Found {len(existing_files)} existing loot images")
    
    # Extract the actual loot array
    loot_array = loot_data[1] if isinstance(loot_data, list) and len(loot_data) == 2 else loot_data
    
    # Prepare download tasks for missing files only
    download_tasks = []
    missing_loot = []
    skipped_count = 0
    
    for loot in loot_array:
        loot_id = loot['lootID']
        loot_name = loot['name']
        loot_type = loot['type']
        
        # Check if this loot item has an image
        if 'src' not in loot.get('options', {}):
            skipped_count += 1
            continue
        
        # Check if this loot already exists
        if loot_id not in existing_files:
            src_path = loot['options']['src']
            
            # Construct the full URL
            image_url = f"https://www.nitrotype.com{src_path}"
            
            # Get file extension from src path
            file_ext = os.path.splitext(src_path)[1] or '.png'
            filename = f"static/images/loot/{loot_id}{file_ext}"
            
            download_tasks.append((image_url, filename, f"{loot_name} ({loot_type}, ID: {loot_id})"))
            missing_loot.append(loot_id)
    
    total_missing = len(download_tasks)
    
    if total_missing == 0:
        print_success("All loot images are already downloaded!", "✅")
        return 0
    
    print_step(f"Found {total_missing} missing loot images to download", "🔍")
    print_step(f"Starting parallel download with {max_workers} workers...")
    
    # Download in parallel
    downloaded_count = 0
    failed_downloads = []
    
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        future_to_task = {executor.submit(download_file_parallel, task): task for task in download_tasks}
        
        # Process results as they complete
        for i, future in enumerate(concurrent.futures.as_completed(future_to_task), 1):
            success, filename, item_name = future.result()
            
            # Update progress
            print_progress(i, total_missing, "Downloading missing loot...")
            
            if success:
                downloaded_count += 1
            else:
                failed_downloads.append(item_name)
    
    # Download summary
    print("\n" + "="*50)
    if downloaded_count == total_missing:
        print_success(f"All {downloaded_count} missing loot images downloaded successfully!", "✅")
    else:
        print_warning(f"Downloaded {downloaded_count}/{total_missing} missing loot images", "⚠️")
    
    if skipped_count > 0:
        print_info(f"Skipped {skipped_count} non-image loot items (titles, etc.)")
    
    if failed_downloads:
        print_error(f"Failed loot downloads ({len(failed_downloads)}):")
        for failed in failed_downloads:
            print_error(f"  - {failed}")
    
    return downloaded_count

def update_json_data(existing_data: Dict, cars_data: Dict, loot_data: Dict) -> Dict:
    """Update JSON data with new cars and loot items"""
    updated_data = existing_data.copy()
    
    # Load existing data if it exists
    json_filename = "nitrotype_data.json"
    if os.path.exists(json_filename):
        try:
            with open(json_filename, 'r', encoding='utf-8') as f:
                updated_data = json.load(f)
        except Exception as e:
            print_warning(f"Could not load existing JSON: {e}. Creating new data file.")
            updated_data = {}
    
    # Update cars data
    if cars_data:
        car_array = cars_data[1] if isinstance(cars_data, list) and len(cars_data) == 2 else cars_data
        
        if "CARS" not in updated_data:
            updated_data["CARS"] = []
        
        # Create a map of existing car IDs for quick lookup
        existing_car_ids = {car['id'] for car in updated_data["CARS"]}
        
        # Add new cars only
        new_cars = [car for car in car_array if car['id'] not in existing_car_ids]
        
        if new_cars:
            updated_data["CARS"].extend(new_cars)
            print_success(f"Added {len(new_cars)} new cars to data file", "➕")
        else:
            print_info("No new cars to add to data file")
    
    # Update loot data
    if loot_data:
        loot_array = loot_data[1] if isinstance(loot_data, list) and len(loot_data) == 2 else loot_data
        
        if "LOOT" not in updated_data:
            updated_data["LOOT"] = []
        
        # Create a map of existing loot IDs for quick lookup
        existing_loot_ids = {loot['lootID'] for loot in updated_data["LOOT"]}
        
        # Add new loot items only
        new_loot = [loot for loot in loot_array if loot['lootID'] not in existing_loot_ids]
        
        if new_loot:
            updated_data["LOOT"].extend(new_loot)
            print_success(f"Added {len(new_loot)} new loot items to data file", "➕")
        else:
            print_info("No new loot items to add to data file")
    
    return updated_data

def main():
    # Clear screen and show banner
    os.system('cls' if os.name == 'nt' else 'clear')
    
    print(f"\n{Colors.BOLD}{Colors.MAGENTA}{'╔' + '═' * 58 + '╗'}{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}║{Colors.RESET}{Colors.BG_MAGENTA}{Colors.BOLD}{Colors.WHITE}{' NITROTYPE DATA UPDATER ':<58}{Colors.RESET}{Colors.BOLD}{Colors.MAGENTA}║{Colors.RESET}")
    print(f"{Colors.BOLD}{Colors.MAGENTA}{'╚' + '═' * 58 + '╝'}{Colors.RESET}")
    print(f"{Colors.GRAY}Updates only missing files and data{Colors.RESET}\n")
    
    start_time = time.time()
    
    # Check if curl is available
    try:
        subprocess.run(['curl', '--version'], capture_output=True, check=True)
        print_success("curl is available", "🔧")
    except (subprocess.CalledProcessError, FileNotFoundError):
        print_error("curl is not installed or not in PATH", "❌")
        print_info("Please install curl:")
        print_info("  macOS: brew install curl")
        print_info("  Ubuntu/Debian: sudo apt install curl")
        print_info("  Windows: Download from https://curl.se/windows/")
        return
    
    # Display existing file counts
    print_header("📁 CHECKING EXISTING FILES")
    existing_cars = get_existing_car_files()
    existing_loot = get_existing_loot_files()
    
    print_info(f"Found {len(existing_cars['base'])} base car images")
    print_info(f"Found {len(existing_cars['hue'])} hue variations")
    print_info(f"Found {len(existing_loot)} loot images")
    
    # Scrape both car and loot data
    print_header("📡 FETCHING LATEST DATA")
    cars_data, loot_data = scrape_data()
    
    if not cars_data and not loot_data:
        print_error("No data found. Exiting.", "❌")
        return
    
    # Prepare data for JSON
    output_data = {}
    
    if cars_data:
        output_data["CARS"] = cars_data[1] if isinstance(cars_data, list) and len(cars_data) == 2 else cars_data
        print_success(f"Found {len(output_data['CARS'])} total cars", "🚗")
    
    if loot_data:
        output_data["LOOT"] = loot_data[1] if isinstance(loot_data, list) and len(loot_data) == 2 else loot_data
        print_success(f"Found {len(output_data['LOOT'])} total loot items", "🎁")
        
        # Count different types of loot
        loot_types = {}
        for loot in output_data["LOOT"]:
            loot_type = loot.get('type', 'unknown')
            loot_types[loot_type] = loot_types.get(loot_type, 0) + 1
        
        print_info("Loot breakdown:")
        for loot_type, count in sorted(loot_types.items()):
            color = Colors.CYAN if count > 10 else Colors.YELLOW
            print(f"  {color}• {loot_type}: {count}{Colors.RESET}")
    
    # Update JSON data with new items only
    json_filename = "nitrotype_data.json"
    try:
        updated_data = update_json_data(output_data, cars_data, loot_data)
        
        with open(json_filename, 'w', encoding='utf-8') as f:
            json.dump(updated_data, f, indent=2, ensure_ascii=False)
        
        total_cars = len(updated_data.get("CARS", []))
        total_loot = len(updated_data.get("LOOT", []))
        print_success(f"Data saved to {json_filename} ({total_cars} cars, {total_loot} loot items)", "💾")
    except Exception as e:
        print_error(f"Failed to save JSON file: {e}", "❌")
        return
    
    # Set worker counts based on system capabilities
    import multiprocessing
    cpu_count = multiprocessing.cpu_count()
    
    # Download missing car images (parallel)
    car_download_count = 0
    if cars_data:
        workers = min(15, cpu_count * 4)
        car_download_count = download_car_images_parallel(cars_data, max_workers=workers)
    
    # Download missing car hue variations (parallel)
    hue_download_count = 0
    if cars_data:
        workers = min(25, cpu_count * 6)
        hue_download_count = download_car_hue_variations_parallel(cars_data, max_workers=workers)
    
    # Download missing loot images (parallel)
    loot_download_count = 0
    if loot_data:
        workers = min(10, cpu_count * 3)
        loot_download_count = download_loot_images_parallel(loot_data, max_workers=workers)
    
    # Final summary
    total_time = time.time() - start_time
    print_header("📊 UPDATE SUMMARY")
    
    total_downloads = car_download_count + hue_download_count + loot_download_count
    
    if total_downloads > 0:
        print(f"{Colors.BOLD}New files downloaded:{Colors.RESET}")
        if car_download_count > 0:
            print(f"  {Colors.GREEN}✓ {car_download_count} missing car images{Colors.RESET}")
        if hue_download_count > 0:
            print(f"  {Colors.GREEN}✓ {hue_download_count} missing hue variations{Colors.RESET}")
        if loot_download_count > 0:
            print(f"  {Colors.GREEN}✓ {loot_download_count} missing loot images{Colors.RESET}")
        
        print(f"\n{Colors.GREEN}✅ Data updated in '{json_filename}'{Colors.RESET}")
    else:
        print_success("Everything is already up to date! No new files needed.", "✅")
    
    # Show final counts
    print(f"\n{Colors.BOLD}Current totals:{Colors.RESET}")
    final_cars = get_existing_car_files()
    final_loot = get_existing_loot_files()
    
    print(f"  {Colors.CYAN}• {len(final_cars['base'])} base car images{Colors.RESET}")
    print(f"  {Colors.CYAN}• {len(final_cars['hue'])} hue variations{Colors.RESET}")
    print(f"  {Colors.CYAN}• {len(final_loot)} loot images{Colors.RESET}")
    
    print(f"\n{Colors.GRAY}{'─' * 50}{Colors.RESET}")
    print(f"{Colors.BOLD}⏱️  Total execution time: {Colors.CYAN}{total_time:.2f} seconds{Colors.RESET}")
    print(f"{Colors.BOLD}✨ {Colors.MAGENTA}Update completed successfully!{Colors.RESET}")
    print(f"{Colors.GRAY}{'─' * 50}{Colors.RESET}\n")

if __name__ == "__main__":
    main() 