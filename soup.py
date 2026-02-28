import subprocess
import concurrent.futures
import argparse
import re
import os
import shutil
from pathlib import Path

# ==========================================
# 1. PARSERS & EXECUTORS (The Worker Functions)
# ==========================================

def search_winget(query):
    packages = []
    try:
        # --source winget prevents it from searching the slower msstore
        result = subprocess.run(["winget", "search", query, "--source", "winget"], 
                                capture_output=True, text=True, check=False)
        if result.returncode != 0: return packages
        
        parsing_data = False 
        for line in result.stdout.strip().splitlines():
            if not line.strip(): continue
            if line.startswith("---"):
                parsing_data = True
                continue
            if parsing_data:
                columns = re.split(r'\s{2,}', line.strip())
                if len(columns) >= 3:
                    packages.append({"name": columns[0], "id": columns[1], "version": columns[2], "source": "winget"})
    except FileNotFoundError:
        pass
    return packages

def search_scoop(query):
    packages = []
    try:
        result = subprocess.run(["scoop", "search", query], 
                                capture_output=True, text=True, check=False)
        if result.returncode != 0: return packages
        
        # Scoop output is usually: 'bucket_name' bucket: \n app_name (version)
        for line in result.stdout.splitlines():
            match = re.search(r'^([a-zA-Z0-9\-\_]+)\s+\((.*?)\)', line.strip())
            if match:
                packages.append({"name": match.group(1), "id": match.group(1), "version": match.group(2), "source": "scoop"})
    except FileNotFoundError:
        pass
    return packages

def search_choco(query):
    packages = []
    try:
        # --limit to keep it fast
        result = subprocess.run(["choco", "search", query, "--limit=10"], 
                                capture_output=True, text=True, check=False)
        for line in result.stdout.splitlines():
            # Choco outputs: name version
            match = re.search(r'^([a-zA-Z0-9\-\_]+)\s+([0-9\.]+)', line.strip())
            if match:
                packages.append({"name": match.group(1), "id": match.group(1), "version": match.group(2), "source": "choco"})
    except FileNotFoundError:
        pass
    return packages

# ==========================================
# 2. CORE ENGINES
# ==========================================

def apply_priority_filter(raw_results):
    priority_map = {"scoop": 1, "winget": 2, "choco": 3}
    unique_packages = {}
    
    for pkg in raw_results:
        key = pkg["name"].lower()
        if key not in unique_packages:
            unique_packages[key] = pkg
        else:
            existing_source = unique_packages[key]["source"]
            new_source = pkg["source"]
            if priority_map[new_source] < priority_map[existing_source]:
                unique_packages[key] = pkg
                
    return list(unique_packages.values())

def cook_soup(query):
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        f_winget = executor.submit(search_winget, query)
        f_scoop = executor.submit(search_scoop, query)
        f_choco = executor.submit(search_choco, query)
        
        results.extend(f_winget.result())
        results.extend(f_scoop.result())
        results.extend(f_choco.result())
        
    return apply_priority_filter(results)

# ==========================================
# 3. COMMAND LOGIC
# ==========================================

def execute_install(source, package_id):
    commands = {
        "scoop": ["scoop", "install", package_id],
        "winget": ["winget", "install", "--id", package_id, "--exact", "--accept-package-agreements", "--accept-source-agreements"],
        "choco": ["choco", "install", package_id, "-y"]
    }
    command = commands.get(source)
    if not command: return print("Error: Unknown package manager.")

    try:
        subprocess.run(command, check=True) # Native progress bars shown
        print("\n[+] Installation complete!")
    except subprocess.CalledProcessError:
        print(f"\n[-] Error: {source} failed to install {package_id}.")

def execute_upgrade():
    print("Initiating full system upgrade (Syu)...\n")
    print(">>> [1/3] Upgrading Scoop...")
    subprocess.run(["scoop", "update"], check=False)
    subprocess.run(["scoop", "update", "*"], check=False)
    
    print("\n>>> [2/3] Upgrading WinGet...")
    subprocess.run(["winget", "upgrade", "--all", "--accept-package-agreements", "--accept-source-agreements"], check=False)
    
    print("\n>>> [3/3] Upgrading Chocolatey...")
    subprocess.run(["choco", "upgrade", "all", "-y"], check=False)
    print("\n[+] System upgrade complete!")

def execute_cleanup():
    print("Sweeping up caches and leftover installers (Sc)...\n")
    
    print(">>> Cleaning Scoop...")
    subprocess.run(["scoop", "cleanup", "*"], capture_output=True, check=False) 
    subprocess.run(["scoop", "cache", "rm", "*"], capture_output=True, check=False)
    
    print(">>> Cleaning Chocolatey...")
    subprocess.run(["choco", "cache", "remove"], capture_output=True, check=False)
    
    print(">>> Hunting down orphaned temp folders...")
    temp_dir = Path(os.environ.get("TEMP", "C:\\Windows\\Temp"))
    targets = [temp_dir / "WinGet", temp_dir / "chocolatey"]
    
    for target in targets:
        if target.exists() and target.is_dir():
            try:
                shutil.rmtree(target)
                print(f"    [X] Nuked: {target.name}")
            except Exception as e:
                print(f"    [-] Could not clear {target.name}: {e}")
        else:
            print(f"    [OK] {target.name} is already clean.")
            
    print("\n[+] Cleanup complete! Disk space recovered.")

# ==========================================
# 4. CLI INTERFACE
# ==========================================

def main():
    parser = argparse.ArgumentParser(description="Soup: A unified Windows package manager.")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Search
    search_parser = subparsers.add_parser("search", help="Search for a package")
    search_parser.add_argument("query", help="Package to find")
    
    # Install
    install_parser = subparsers.add_parser("install", help="Install a package")
    install_parser.add_argument("package_id", help="Exact ID of the package")
    install_parser.add_argument("--source", choices=["scoop", "winget", "choco"], required=True, help="Manager to use")
    
    # Maintenance
    subparsers.add_parser("upgrade", help="Upgrade all packages")
    subparsers.add_parser("cleanup", help="Remove caches and temp files")

    args = parser.parse_args()

    if args.command == "search":
        print(f"Cooking Soup for '{args.query}'...\n")
        results = cook_soup(args.query)
        if not results:
            print("No packages found.")
            return
            
        # Format the output table nicely
        print(f"{'NAME':<30} | {'VERSION':<15} | {'SOURCE':<10} | {'ID'}")
        print("-" * 80)
        for pkg in results:
            # Truncate long names to keep the table clean
            name = pkg['name'][:27] + '...' if len(pkg['name']) > 30 else pkg['name']
            print(f"{name:<30} | {pkg['version']:<15} | {pkg['source']:<10} | {pkg['id']}")
            
    elif args.command == "install":
        print(f"Installing {args.package_id} via {args.source}...")
        execute_install(args.source, args.package_id)
        
    elif args.command == "upgrade":
        execute_upgrade()
        
    elif args.command == "cleanup":
        execute_cleanup()
        
    else:
        parser.print_help()

if __name__ == "__main__":
    # Gracefully handle Ctrl+C interrupts so it doesn't spit out a massive Python traceback
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[!] Operation cancelled by user. Exiting Soup.")