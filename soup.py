import subprocess
import concurrent.futures
import argparse
import re
import os
import shutil
import sys
import winreg
from pathlib import Path


# ==========================================
# 1. PARSERS & EXECUTORS (The Worker Functions)
# ==========================================

def search_winget(query):
    packages = []
    try:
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

        for line in result.stdout.splitlines():
            match = re.search(r'^([a-zA-Z0-9\-\_]+)\s+\((.*?)\)', line.strip())
            if match:
                packages.append(
                    {"name": match.group(1), "id": match.group(1), "version": match.group(2), "source": "scoop"})
    except FileNotFoundError:
        pass
    return packages


def search_choco(query):
    packages = []
    try:
        result = subprocess.run(["choco", "search", query, "--limit=10"],
                                capture_output=True, text=True, check=False)
        for line in result.stdout.splitlines():
            match = re.search(r'^([a-zA-Z0-9\-\_]+)\s+([0-9\.]+)', line.strip())
            if match:
                packages.append(
                    {"name": match.group(1), "id": match.group(1), "version": match.group(2), "source": "choco"})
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
# 3. COMMAND LOGIC (Install, Upgrade, Cleanup)
# ==========================================

def execute_install(query, source=None):
    # 1. MANUAL OVERRIDE MODE
    if source:
        package_id = query
        print(f"Forcing installation of {package_id} via {source}...")
        best_source = source

    # 2. LAZY AUTO-MODE
    else:
        print(f"Searching for the best match for '{query}'...\n")
        results = cook_soup(query) # This already filters by priority (Scoop > WinGet > Choco)

        if not results:
            print(f"[-] Could not find any packages matching '{query}'.")
            return

        # Try to find a perfect match for the name or ID to avoid installing random plugins
        best_match = None
        for pkg in results:
            if query.lower() == pkg['name'].lower() or query.lower() == pkg['id'].lower():
                best_match = pkg
                break

        # If no exact match, just trust the first result from our prioritized list
        if not best_match:
            best_match = results[0]

        package_id = best_match['id']
        best_source = best_match['source']
        package_name = best_match['name']

        print(f"[+] Auto-selected: {package_name} ({package_id})")
        print(f"    Priority Source: {best_source}")
        print("    Starting installation...\n")

    # 3. EXECUTION
    commands = {
        "scoop": ["scoop", "install", package_id],
        "winget": ["winget", "install", "--id", package_id, "--exact", "--accept-package-agreements", "--accept-source-agreements"],
        "choco": ["choco", "install", package_id, "-y"]
    }

    command = commands.get(best_source)
    if not command: return print("[-] Error: Unknown package manager.")

    try:
        subprocess.run(command, check=True)
        print("\n[+] Installation complete!")
    except subprocess.CalledProcessError:
        print(f"\n[-] Error: {best_source} failed to install {package_id}.")


def execute_upgrade():
    print("Initiating full system upgrade (Syu)...\n")
    print(">>> [1/3] Upgrading Scoop...")
    subprocess.run(["scoop", "update"], check=False)
    subprocess.run(["scoop", "update", "*"], check=False)

    print("\n>>> [2/3] Upgrading WinGet...")
    subprocess.run(["winget", "upgrade", "--all", "--accept-package-agreements", "--accept-source-agreements"],
                   check=False)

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
# 4. SELF-MANAGEMENT (Setup & Uninstall)
# ==========================================

def get_install_dir():
    # Targets C:\Users\<User>\AppData\Local\Programs\Soup
    return Path(os.environ.get("LOCALAPPDATA", "C:\\")) / "Programs" / "Soup"


def execute_setup():
    print("Initiating Soup system integration...\n")

    if not getattr(sys, 'frozen', False):
        print("[-] Error: You must compile Soup to an .exe before running setup.")
        print("    Run: python -m PyInstaller --onefile soup.py")
        return

    current_exe = Path(sys.executable)
    target_dir = get_install_dir()
    target_exe = target_dir / "soup.exe"

    try:
        print(f">>> Creating directory: {target_dir}")
        target_dir.mkdir(parents=True, exist_ok=True)
        print(">>> Copying executable...")
        shutil.copy2(current_exe, target_exe)
    except Exception as e:
        print(f"[-] Failed to copy files: {e}")
        return

    print(">>> Updating Windows Registry (User PATH)...")
    try:
        registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_ALL_ACCESS)
        current_path, _ = winreg.QueryValueEx(registry_key, "Path")

        # Split PATH securely to avoid partial matches
        path_parts = [p.strip() for p in current_path.split(";") if p.strip()]

        if str(target_dir) not in path_parts:
            path_parts.append(str(target_dir))
            new_path = ";".join(path_parts)
            winreg.SetValueEx(registry_key, "Path", 0, winreg.REG_EXPAND_SZ, new_path)
            print("    [X] PATH updated successfully!")
        else:
            print("    [OK] Soup is already in your PATH.")

        winreg.CloseKey(registry_key)
    except Exception as e:
        print(f"[-] Failed to update registry: {e}")
        return

    print("\n[+] Setup Complete! Soup is now globally installed.")
    print("[!] IMPORTANT: You must close and reopen this terminal window for the PATH changes to take effect.")


def execute_uninstall():
    print("Initiating Soup uninstallation...\n")
    target_dir = get_install_dir()

    print(">>> Removing Soup from Windows Registry (User PATH)...")
    try:
        registry_key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment", 0, winreg.KEY_ALL_ACCESS)
        current_path, _ = winreg.QueryValueEx(registry_key, "Path")

        path_parts = [p.strip() for p in current_path.split(";") if p.strip()]

        if str(target_dir) in path_parts:
            path_parts.remove(str(target_dir))
            new_path = ";".join(path_parts)
            winreg.SetValueEx(registry_key, "Path", 0, winreg.REG_EXPAND_SZ, new_path)
            print("    [X] PATH cleaned successfully!")
        else:
            print("    [OK] Soup was not found in your PATH.")

        winreg.CloseKey(registry_key)
    except Exception as e:
        print(f"[-] Failed to clean registry: {e}")

    print("\n[+] System unlinked.")
    print("[!] Because Windows locks running executables, please manually delete the Soup folder:")
    print(f"    rm -r '{target_dir}'")


# ==========================================
# 5. CLI INTERFACE
# ==========================================

def main():
    parser = argparse.ArgumentParser(description="Soup: A unified Windows package manager.")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Core Commands
    search_parser = subparsers.add_parser("search", help="Search for a package")
    search_parser.add_argument("query", help="Package to find")

    install_parser = subparsers.add_parser("install", help="Install a package (Lazy mode enabled)")
    install_parser.add_argument("package", help="Name or exact ID of the package")
    install_parser.add_argument("--source", choices=["scoop", "winget", "choco"], required=False,
                                help="Force a specific manager (optional)")

    subparsers.add_parser("upgrade", help="Upgrade all packages")
    subparsers.add_parser("cleanup", help="Remove caches and temp files")

    # Management Commands
    subparsers.add_parser("setup", help="Install Soup permanently to your system PATH")
    subparsers.add_parser("uninstall", help="Remove Soup from your system PATH")

    args = parser.parse_args()

    if args.command == "search":
        print(f"Cooking Soup for '{args.query}'...\n")
        results = cook_soup(args.query)
        if not results:
            print("No packages found.")
            return

        print(f"{'NAME':<30} | {'VERSION':<15} | {'SOURCE':<10} | {'ID'}")
        print("-" * 80)
        for pkg in results:
            name = pkg['name'][:27] + '...' if len(pkg['name']) > 30 else pkg['name']
            print(f"{name:<30} | {pkg['version']:<15} | {pkg['source']:<10} | {pkg['id']}")

    elif args.command == "install":
        execute_install(args.package, args.source)

    elif args.command == "upgrade":
        execute_upgrade()

    elif args.command == "cleanup":
        execute_cleanup()

    elif args.command == "setup":
        execute_setup()

    elif args.command == "uninstall":
        execute_uninstall()

    else:
        parser.print_help()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[!] Operation cancelled by user. Exiting Soup.")