# PC Cleaner

A local-first disk cleaner for Windows, macOS, and Linux. It runs a small
web page on your own computer (http://127.0.0.1:8765), so there is nothing
to install beyond Python and nothing sent over the internet.

## What it does
- Detects your operating system automatically and scans the right places for it
- Finds temp files, browser and app caches, crash dumps, and old installers
- Shows every file with its size, location, and what it is before anything is removed
- Moves selected files to the Recycle Bin or Trash, so mistakes are recoverable
- Live activity page and a saved log of everything removed

## Built to be safe
- Never scans system folders, Documents, or Desktop for deletion
- Protects gaming and creator files by default (Minecraft, mods, launchers, OBS, editors)
- A Protect page auto-scans your personal folders so you can choose files to keep forever
- Only touches files you own and skips anything modified in the last 24 hours

## Run it
    python pc_cleaner.py
