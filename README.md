# PC Cleaner

A local-first disk cleaner for Windows, macOS, and Linux. It runs a small web page on your own computer (`http://127.0.0.1:8765`), so there is nothing to install beyond Python and nothing is ever sent over the internet.

It finds temp files, caches, crash dumps, and old installers, shows you everything first, and moves only what you tick to the Recycle Bin or Trash.

## Features

- **Detects your operating system automatically** and scans the right places for it
- **Preview first.** Every file is listed with its size, location, and what it is before anything is removed
- **Recoverable.** Files go to the Recycle Bin (Windows) or Trash (macOS / Linux), not permanent deletion
- **Activity page.** Live status, a searchable list of everything removed, and a saved log
- **Protect page.** Auto-scans your personal folders so you can choose files and folders to keep forever
- **Gaming and creator friendly.** Minecraft, mods, launchers, OBS, and editing tools are protected by default

## Safety

- Only scans junk locations: temp folders, caches, crash dumps, and old installers in Downloads
- Never scans Windows, Program Files, or system folders
- Never offers Documents, Desktop, Pictures, Videos, or Music for deletion
- Skips anything modified in the last 24 hours (it may be in use)
- On macOS and Linux, only touches files you own and skips shortcuts and special files
- Only deletes files that appeared in the scan you just reviewed

> **Use at your own risk.** Always read the list before clicking delete. Start with just **Temp files** the first time, restart your computer, and check that everything works before cleaning more.

## Requirements

- Python 3.8 or newer
- A web browser
- The `send2trash` package (installed automatically on first run)

## Setup

### Windows

1. **Install Python** from [python.org/downloads](https://www.python.org/downloads/). During setup, tick **Add python.exe to PATH**.
2. **Download** `pc_cleaner.py` and note the folder you saved it in (for example `Downloads`).
3. **Open Command Prompt** (press the Windows key, type `cmd`, press Enter).
4. **Go to the folder** and run it:

   ```
   cd /d C:\Users\YourName\Downloads
   py pc_cleaner.py
   ```

   If `py` is not recognized, try `python pc_cleaner.py`.

5. Your browser opens the page automatically. If it does not, go to `http://127.0.0.1:8765`.

### macOS

1. **Open Terminal** (press Cmd + Space, type `Terminal`, press Enter).
2. **Check for Python 3:**

   ```
   python3 --version
   ```

   If it is missing, macOS will offer to install the developer tools. You can also install Python from [python.org/downloads](https://www.python.org/downloads/) or with Homebrew: `brew install python`.

3. **Go to the folder** where you saved `pc_cleaner.py` and run it:

   ```
   cd ~/Downloads
   python3 pc_cleaner.py
   ```

4. macOS may ask whether Terminal can access folders like Downloads or Documents. Click **Allow**, or the scan may miss files. If results look empty, open **System Settings > Privacy & Security > Full Disk Access** and enable Terminal.
5. Your browser opens the page automatically. If it does not, go to `http://127.0.0.1:8765`.

### Linux

1. **Install Python 3** if it is not already there:

   ```
   # Debian / Ubuntu / Mint
   sudo apt install python3 python3-pip

   # Fedora
   sudo dnf install python3 python3-pip

   # Arch
   sudo pacman -S python python-pip
   ```

2. **Go to the folder** where you saved `pc_cleaner.py` and run it:

   ```
   cd ~/Downloads
   python3 pc_cleaner.py
   ```

3. Your browser opens the page automatically. If it does not, go to `http://127.0.0.1:8765`.

Files are moved to your desktop's Trash (`~/.local/share/Trash`), so a desktop environment with Trash support is needed to restore them.

### If setup says it cannot install `send2trash`

Some systems (recent Homebrew Python on macOS, and many Linux distros) block installing packages system-wide. Use a virtual environment instead:

```
python3 -m venv cleaner-env
source cleaner-env/bin/activate        # Windows: cleaner-env\Scripts\activate
pip install send2trash
python pc_cleaner.py
```

## How to use it

1. **Scan.** Click **Scan this PC**. Categories appear with their file counts and sizes.
2. **Review.** Click a category to see every file. Untick anything you want to keep. Old installers start unticked.
3. **Delete.** Click **Move selected to Recycle Bin / Trash**. Nothing is removed until you confirm.
4. **Check the activity page** to see what was removed, where it was, and what it was doing on your computer.
5. **Free the space.** Files still count as used until you empty the Recycle Bin or Trash.

To stop the program, press `Ctrl + C` in the terminal window.

## Protecting files you want to keep

Open **Choose files to protect** (`http://127.0.0.1:8765/protect`). It scans your personal folders automatically and lists documents, pictures, videos, code projects, and gaming or creator folders. Tick anything the cleaner should never touch and click **Save protected list**. You can open folders to protect individual files inside them.

This page only reads. It does not delete, move, or change anything, and nothing leaves your computer.

You can also protect by name. Create a text file called `.pc_cleaner_keep.txt` in your home folder and add one word per line. Any path containing that word is skipped.

## Where things are saved

All of these are in your home folder:

| File | What it holds |
| --- | --- |
| `pc_cleaner_log.txt` | A log of every file removed |
| `.pc_cleaner_protected.json` | Files and folders you protected on the Protect page |
| `.pc_cleaner_keep.txt` | Optional protected words you add yourself |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Missing dependency` or install error | Run `python -m pip install send2trash` using the same Python you run the script with. On Windows with several Pythons, use `py -3 -m pip install send2trash`. |
| `python` opens the Microsoft Store (Windows) | Use `py pc_cleaner.py` instead, or install Python from python.org. |
| `python3: command not found` | Install Python 3 (see Setup for your system). |
| Page does not open | Go to `http://127.0.0.1:8765` yourself. |
| `Address already in use` | Another copy is running. Close it, or change `PORT` near the top of the script. |
| A few files say "Not removed" | The file was open in another program. Close that program and scan again. |
| Mac scan finds almost nothing | Give Terminal access in System Settings > Privacy & Security > Full Disk Access. |

## Supported devices

Windows, macOS, and Linux computers (including a Chromebook with Linux turned on). iPhones, iPads, and Android phones do not allow programs like this to clean other apps' files, so they are not supported.

## Status

Developed and tested mainly on Windows and Linux. The macOS locations are included but have had less real-world testing, so please open an issue if something looks wrong on a Mac.

## License

MIT License

Copyright (c) 2026 MyNameIsJeff552

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
