# Soup 
**Universal wrapper for all package managers on Windows**

Soup puts the ‘Arch Linux’ experience on Windows by providing a single super fast command combining **Scoop**, **WinGet** and **Chocolatey**.

## 📋 Features
- **Simultaneous Searches** - Performs searches in all 3 package managers simultaneously.
- **Priority Order Logic** - Automatically prefers `Scoop` > `WinGet` > `Choco`.
- **Lazy Installation** - Each time you do a `soup install `, it will automatically find the best place to install from.
- **Automatic Cache Cleanup** - Use `soup cleanup` to remove caches and orphaned temp installers.
- **Easy Setup** - Run `soup setup` to automatically add itself to your Windows PATH.

## 💽 Install Instructions
1. Download the `Soup_v1.1.0_Windows.zip` from the [Releases](link-to-your-repo/releases) page.
2. Extract the folder.
3. Double Click `install.bat`.
4. Close and restart the terminal.

## 🛠 Usage
| Command | Function |
| --- | --- |
| `soup search ` | Searches files from all repositories |
| `soup install ` | Installs the best match found in all repositories |
| `soup install  --source winget` | Forces an install from only the specified source |
| `soup upgrade` | Upgrades all packages installed on your system |
| `soup cleanup` | Performs a full cleanup of installers and caches |