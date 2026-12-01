#!/usr/bin/env python3
"""
PC Cleaner - runs a small web page on YOUR computer (http://127.0.0.1:8765).

- Scans for junk: temp files, caches, crash dumps, old installers.
- Never offers gaming / creator files (Minecraft, mods, Steam, OBS, etc.).
- You review the list, untick anything, then click Move to Recycle Bin.
- Everything goes to the Recycle Bin, so you can restore it.

Run:
    pip install send2trash
    python pc_cleaner.py
"""
import json, os, platform, secrets, stat, subprocess, sys, tempfile, threading, time, webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def _import_send2trash():
    from send2trash import send2trash as fn
    return fn


try:
    send2trash = _import_send2trash()
except ImportError:
    import importlib, site
    print("First run: installing the 'send2trash' helper (it moves files to the Recycle Bin / Trash)...")
    base = [sys.executable, "-m", "pip", "install", "--user", "send2trash"]
    ok = subprocess.call(base) == 0 or subprocess.call(base + ["--break-system-packages"]) == 0
    try:
        importlib.invalidate_caches()
        site.addsitedir(site.getusersitepackages())
        send2trash = _import_send2trash()
    except ImportError:
        sys.exit("Could not install send2trash automatically. Run this, then start again:\n"
                 f"  {sys.executable} -m pip install send2trash")

PORT = 8765


def device_label():
    names = {"Windows": "Windows", "Darwin": "macOS", "Linux": "Linux"}
    name = names.get(SYSTEM, SYSTEM or "Unknown")
    if SYSTEM == "Darwin":
        ver = platform.mac_ver()[0]
        detail = f"{name} {ver}".strip()
    elif SYSTEM == "Windows":
        detail = f"{name} {platform.release()}"
    else:
        detail = name
    return f"{detail} ({platform.machine() or 'unknown CPU'})"

TOKEN = secrets.token_urlsafe(24)
HOME = Path.home()
SYSTEM = platform.system()
MAX_PER_CATEGORY = 4000
MIN_AGE_SECONDS = 24 * 3600          # skip anything touched in the last day (likely in use)
INSTALLER_AGE_SECONDS = 30 * 24 * 3600

# Anything whose path contains one of these is NEVER listed or deleted.
PROTECTED_WORDS = [
    "minecraft", ".minecraft", "prismlauncher", "multimc", "curseforge", "modrinth",
    "atlauncher", "technic", "gdlauncher", "feather", "badlion", "lunarclient", ".lunarclient",
    "steam", "steamapps", "epic games", "epicgameslauncher", "riot games", "battle.net",
    "gog galaxy", "origin", "ubisoft", "roblox", "obs-studio", "obs studio", "streamlabs",
    "twitch", "youtube", "davinci", "premiere", "after effects", "audacity", "blender",
    "unity", "unreal", "godot", "mods", "modpack", "resourcepack", "shaderpack", "saves",
    "keepass", "bitwarden", "1password", ".ssh", ".gnupg", "wallet",
    "davinc", "millennium",   # DaVinci Resolve (incl. shortened lock-file name), Steam Millennium
]
# Folders never scanned at all.
NEVER_ROOTS = ["windows", "program files", "program files (x86)", "system32", "/usr", "/bin",
               "/etc", "/system", "/library/apple"]
USER_KEEP_FILE = HOME / ".pc_cleaner_keep.txt"   # one extra protected word per line
PROTECT_FILE = HOME / ".pc_cleaner_protected.json"   # files/folders chosen on the Protect page


def norm(path: str) -> str:
    return str(path).lower().replace("\\", "/")


def saved_protected():
    """Paths the person chose on the Protect page: [{"path": str, "dir": bool}]."""
    try:
        data = json.loads(PROTECT_FILE.read_text(encoding="utf-8"))
        return [d for d in data if isinstance(d, dict) and isinstance(d.get("path"), str)]
    except (OSError, ValueError):
        return []


def builtin_words():
    words = list(PROTECTED_WORDS)
    if SYSTEM == "Darwin":
        words += ["com.apple.", "icloud", "cloudkit", "mobile documents"]   # leave macOS/iCloud internals alone
    try:
        words += [l.strip().lower() for l in USER_KEEP_FILE.read_text().splitlines() if l.strip()]
    except OSError:
        pass
    return words


def protected_words():
    words = builtin_words()
    for d in saved_protected():
        w = norm(d["path"])
        words.append(w + "/" if d.get("dir") else w)   # trailing slash = "this folder and everything inside"
    return words


def is_protected(path: str, words) -> bool:
    low = path.lower().replace("\\", "/")
    lowd = low + "/"
    if any(w in lowd for w in words):
        return True
    parts = low.split("/")
    return any(r in parts for r in ("program files", "program files (x86)", "system32"))


def env(name, default=""):
    return Path(os.environ.get(name, default)) if os.environ.get(name, default) else None


def category_roots():
    """Return {category: (description, [roots], default_checked, filter)}."""
    cats = {}
    if SYSTEM == "Windows":
        local = env("LOCALAPPDATA")
        temp = env("TEMP")
        cats["Temp files"] = ("Temporary files left by programs", [p for p in [temp, local / "Temp" if local else None] if p], True, None)
        if local:
            cats["Browser caches"] = ("Cached web pages and images (browsers rebuild these)", [
                local / "Google/Chrome/User Data/Default/Cache",
                local / "Google/Chrome/User Data/Default/Code Cache",
                local / "Microsoft/Edge/User Data/Default/Cache",
                local / "Microsoft/Edge/User Data/Default/Code Cache",
                local / "Mozilla/Firefox/Profiles",
            ], True, "firefox_cache")
            cats["Crash dumps & logs"] = ("Crash reports and error dumps", [local / "CrashDumps", Path("C:/Windows/Minidump")], True, None)
            cats["Thumbnail cache"] = ("Windows thumbnail previews (rebuilt automatically)", [local / "Microsoft/Windows/Explorer"], True, "thumbcache")
    elif SYSTEM == "Darwin":
        cats["Temp files"] = ("Temporary files left by apps", [Path(tempfile.gettempdir())], True, None)
        cats["App caches"] = ("Per-app caches in ~/Library/Caches (apps rebuild these)", [HOME / "Library/Caches"], True, None)
        cats["Crash dumps & logs"] = ("Crash reports and logs", [HOME / "Library/Logs", HOME / "Library/Logs/DiagnosticReports"], True, None)
    else:  # Linux and other Unix-like systems
        xdg_cache = Path(os.environ.get("XDG_CACHE_HOME", HOME / ".cache"))
        cats["Temp files"] = ("Temporary files you own in /tmp", [Path(tempfile.gettempdir())], True, None)
        cats["App caches"] = ("Per-app caches (apps rebuild these, includes browser and thumbnail caches)", [xdg_cache], True, None)
    cats["Old installers"] = ("Setup files in Downloads older than 30 days (unticked by default - check them)",
                              [HOME / "Downloads"], False, "installer")
    return cats


def scan():
    words = protected_words()
    now = time.time()
    results, skipped_protected = {}, 0
    STATE.update(phase="scanning", current="", done=0, total=0)
    for cat, (desc, roots, checked, flt) in category_roots().items():
        files, seen = [], set()
        for root in roots:
            if not root or not root.exists() or str(root) in seen:
                continue
            seen.add(str(root))
            for dp, dn, fn in os.walk(root, onerror=lambda e: None):
                STATE["current"] = dp
                if is_protected(dp, words):
                    skipped_protected += len(fn)
                    dn[:] = []
                    continue
                for f in fn:
                    p = os.path.join(dp, f)
                    low = f.lower()
                    try:
                        if flt == "installer":
                            if dp != str(root) or not low.endswith((".exe", ".msi", ".dmg", ".pkg", ".deb", ".rpm", ".appimage")):
                                continue
                        if flt == "thumbcache" and not low.startswith(("thumbcache", "iconcache")):
                            continue
                        if flt == "firefox_cache" and "cache2" not in dp.lower():
                            continue
                        st = os.lstat(p)
                        if not stat.S_ISREG(st.st_mode):      # skip symlinks, sockets, devices
                            continue
                        if hasattr(os, "getuid") and st.st_uid != os.getuid():
                            continue                           # never touch other users' files
                        age = now - st.st_mtime
                        if age < (INSTALLER_AGE_SECONDS if flt == "installer" else MIN_AGE_SECONDS):
                            continue
                        if is_protected(p, words):
                            skipped_protected += 1
                            continue
                        files.append({"path": p, "size": st.st_size})
                    except OSError:
                        continue
                    if len(files) >= MAX_PER_CATEGORY:
                        break
                if len(files) >= MAX_PER_CATEGORY:
                    break
        files.sort(key=lambda x: -x["size"])
        results[cat] = {"description": desc, "checked": checked, "files": files,
                        "total": sum(f["size"] for f in files)}
    STATE.update(phase="idle", current="")
    return results, skipped_protected



# ---------------------------------------------------------------------------
# Protect page backend: READ-ONLY. Lists things that might be important so the
# person can choose to protect them. Nothing here deletes, moves, or uploads.
# ---------------------------------------------------------------------------
KIND_EXT = {
    "Document": {".doc", ".docx", ".pdf", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".odt", ".md", ".csv", ".pages", ".numbers", ".key", ".rtf"},
    "Picture": {".jpg", ".jpeg", ".png", ".gif", ".heic", ".webp", ".raw", ".cr2", ".nef", ".tif", ".tiff", ".bmp", ".svg"},
    "Video": {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"},
    "Audio": {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg"},
    "Creator project": {".prproj", ".drp", ".psd", ".ai", ".blend", ".aep", ".kdenlive", ".xcf", ".fcpbundle", ".veg", ".wfp", ".flp", ".als", ".logicx", ".band", ".kra"},
    "Archive": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "Code or data": {".py", ".js", ".ts", ".java", ".cs", ".cpp", ".json", ".sql", ".db", ".sqlite"},
    "Game save or mod": {".mcworld", ".mcpack", ".mcaddon", ".mrpack", ".litemod", ".jar", ".schematic", ".nbt", ".sav"},
    "Password or key file": {".kdbx", ".pem", ".key", ".pfx", ".p12", ".wallet"},
}
KIND_WHY = {
    "Document": "A document you may have written or saved.",
    "Picture": "A picture, screenshot, or thumbnail.",
    "Video": "A video. It may be a recording or a finished project.",
    "Audio": "Music or recorded audio.",
    "Creator project": "An editing or design project file.",
    "Archive": "A compressed bundle that may hold backups or downloads.",
    "Code or data": "Code, data, or a database file.",
    "Game save or mod": "A game save, world, or mod file.",
    "Password or key file": "A password vault or security key. Think twice before losing this.",
    "File": "A file in one of your personal folders.",
    "Folder": "A folder. Protecting it keeps everything inside it.",
}
SKIP_NAMES = {"desktop.ini", ".ds_store", "thumbs.db", ".localized"}


def user_dirs():
    vids = "Movies" if SYSTEM == "Darwin" else "Videos"
    names = ["Desktop", "Documents", "Downloads", "Pictures", vids, "Music"]
    out = []
    for base in [HOME] + [d for d in HOME.glob("OneDrive*") if d.is_dir()]:
        for n in names:
            d = base / n
            if d.is_dir() and d not in [x[1] for x in out]:
                label = n if base == HOME else f"{n} ({base.name})"
                out.append((label, d))
    return out


def known_locations():
    """Gaming, creator, and sensitive folders that exist on this computer."""
    roaming = env("APPDATA")
    cands = []
    if SYSTEM == "Windows":
        if roaming:
            cands += [roaming / ".minecraft", roaming / "PrismLauncher", roaming / "ModrinthApp",
                      roaming / "obs-studio", roaming / "Blackmagic Design"]
        cands += [HOME / "curseforge", HOME / "Documents/My Games", HOME / "Documents/curseforge"]
    elif SYSTEM == "Darwin":
        sup = HOME / "Library/Application Support"
        cands += [sup / "minecraft", sup / "PrismLauncher", sup / "obs-studio", sup / "Blackmagic Design", sup / "Steam"]
    else:
        cands += [HOME / ".minecraft", HOME / ".local/share/PrismLauncher", HOME / ".config/obs-studio",
                  HOME / ".local/share/Steam", HOME / ".steam"]
    cands += [HOME / ".ssh", HOME / ".gnupg"]
    return [c for c in cands if c.is_dir()]


def bounded_size(path, deadline, max_files=2000):
    total, n = 0, 0
    for dp, dn, fn in os.walk(path, onerror=lambda e: None):
        for f in fn:
            if n >= max_files or time.time() > deadline:
                return total, True
            try:
                total += os.lstat(os.path.join(dp, f)).st_size
            except OSError:
                pass
            n += 1
    return total, False


def make_entry(path, is_dir, bwords, deadline, st=None):
    path = str(path)
    name = os.path.basename(path.rstrip("\\/")) or path
    try:
        st = st or os.lstat(path)
        mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")
        size, approx = (bounded_size(path, deadline) if is_dir else (st.st_size, False))
    except OSError:
        mtime, size, approx = "", None, False
    kind = "Folder" if is_dir else next((k for k, ex in KIND_EXT.items() if Path(name).suffix.lower() in ex), "File")
    builtin = is_protected(path, bwords)
    why = "Gaming or creator files. Already protected automatically." if builtin else KIND_WHY[kind]
    return {"path": path, "name": name, "is_dir": is_dir, "size": size, "approx": approx,
            "kind": kind, "why": why, "builtin": builtin, "modified": mtime}


def list_entries(directory, limit=300, deadline=None):
    deadline = deadline or time.time() + 10
    bwords = builtin_words()
    out = []
    try:
        with os.scandir(directory) as it:
            for de in it:
                if de.name.lower() in SKIP_NAMES:
                    continue
                try:
                    is_dir = de.is_dir(follow_symlinks=False)
                    if not is_dir and not de.is_file(follow_symlinks=False):
                        continue
                    out.append(make_entry(de.path, is_dir, bwords, deadline, de.stat(follow_symlinks=False)))
                except OSError:
                    continue
                if len(out) >= limit:
                    break
    except OSError:
        pass
    out.sort(key=lambda e: (-(e["size"] or 0), e["name"].lower()))
    return out


def git_projects(deadline):
    skip = {"appdata", "library", "node_modules", ".cache", ".git", "applications", "onedrive", ".npm", ".cargo", ".rustup"}
    found, bwords = [], builtin_words()
    base_depth = len(HOME.parts)
    for dp, dn, fn in os.walk(HOME, onerror=lambda e: None):
        if time.time() > deadline or len(found) >= 100:
            break
        if ".git" in dn:
            found.append(make_entry(dp, True, bwords, deadline))
            dn[:] = []
            continue
        dn[:] = [d for d in dn if d.lower() not in skip and not d.startswith(".")]
        if len(Path(dp).parts) - base_depth >= 3:
            dn[:] = []
    for e in found:
        e["why"] = "A code project. Protecting it keeps every file inside." if not e["builtin"] else e["why"]
    return found


def inside_home(path):
    try:
        home = os.path.realpath(HOME)
        real = os.path.realpath(path)
        return real == home or real.startswith(home + os.sep)
    except OSError:
        return False


def important_scan():
    deadline = time.time() + 25
    sections = []
    for label, d in user_dirs():
        items = list_entries(d, limit=200, deadline=deadline)
        if items:
            sections.append({"name": label, "path": str(d), "entries": items})
    bwords = builtin_words()
    known = [make_entry(c, True, bwords, deadline) for c in known_locations()]
    if known:
        sections.append({"name": "Gaming, creator and security folders", "path": "", "entries": known})
    projects = git_projects(deadline)
    if projects:
        sections.append({"name": "Code projects", "path": "", "entries": projects})
    return {"sections": sections, "saved": [d["path"] for d in saved_protected()],
            "sep": os.sep, "home": str(HOME)}


def save_protected(paths):
    items, seen = [], set()
    for p in paths:
        if not isinstance(p, str) or p in seen or not inside_home(p):
            continue
        seen.add(p)
        items.append({"path": p, "dir": os.path.isdir(p)})
    PROTECT_FILE.write_text(json.dumps(items, indent=1), encoding="utf-8")
    return len(items)


STATE = {"allowed": set(), "cat": {}, "phase": "idle", "current": "",
         "done": 0, "total": 0, "log": []}
LOG_FILE = HOME / "pc_cleaner_log.txt"

APP_HINTS = [("chrome", "Google Chrome"), ("msedge", "Microsoft Edge"), ("edge", "Microsoft Edge"),
             ("firefox", "Mozilla Firefox"), ("discord", "Discord"), ("spotify", "Spotify"),
             ("nvidia", "NVIDIA"), ("onedrive", "OneDrive"), ("zoom", "Zoom"), ("adobe", "Adobe"),
             ("teams", "Microsoft Teams"), ("slack", "Slack"), ("pip", "Python pip"), ("npm", "npm")]
EXT_HINTS = {".tmp": "Temporary file", ".temp": "Temporary file", ".log": "Log file",
             ".dmp": "Crash dump", ".mdmp": "Crash dump", ".etl": "Windows trace log",
             ".db": "Cache database", ".exe": "Installer / program file", ".msi": "Windows installer",
             ".dmg": "Mac installer", ".pkg": "Mac installer", ".deb": "Linux installer",
             ".json": "Cache data", ".jpg": "Cached image", ".png": "Cached image"}
CAT_WHAT = {
    "Temp files": "Left behind by a program while it was running. Nothing has touched it for over a day, so it is just using space.",
    "Browser caches": "A saved copy of a web page or image that the browser keeps to load sites faster. The browser rebuilds these on its own.",
    "Crash dumps & logs": "A record written when a program crashed. It only helps with debugging and is not used day to day.",
    "Thumbnail cache": "Preview pictures Windows keeps for Explorer. Windows rebuilds them automatically.",
    "App caches": "Data an app saved to speed itself up. The app recreates it when needed.",
    "Trash & thumbnails": "Preview pictures kept by your desktop. They are recreated automatically.",
    "Old installers": "A setup file you downloaded over 30 days ago. It is not running, and you can download it again if needed.",
}


def describe(path, cat):
    low = path.lower().replace("\\", "/")
    app = next((n for k, n in APP_HINTS if "/" + k in low), None)
    kind = EXT_HINTS.get(Path(path).suffix.lower(), "File")
    who = f" from {app}" if app else ""
    return f"{kind}{who}. {CAT_WHAT.get(cat, 'Looks like leftover junk.')}"


def log_event(path, cat, size, status, error=""):
    entry = {"time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "name": os.path.basename(path),
             "folder": os.path.dirname(path), "size": size, "category": cat,
             "what": describe(path, cat), "status": status, "error": error}
    STATE["log"].append(entry)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(f"{entry['time']} | {status} | {path} | {size} bytes | {entry['what']} {error}\n")
    except OSError:
        pass


def delete(paths):
    words = protected_words()
    freed, done, failed = 0, 0, []
    STATE.update(phase="deleting", done=0, total=len(paths))
    for i, p in enumerate(paths):
        cat = STATE["cat"].get(p, "")
        STATE["current"] = p
        size = 0
        if p not in STATE["allowed"] or is_protected(p, words):
            failed.append({"path": p, "error": "Not in last scan or protected"})
            log_event(p, cat, 0, "Not removed", "Not in last scan or protected")
        else:
            try:
                size = os.path.getsize(p)
                send2trash(p)
                freed += size
                done += 1
                log_event(p, cat, size, "Moved to Recycle Bin")
            except Exception as e:
                failed.append({"path": p, "error": str(e)[:120]})
                log_event(p, cat, size, "Not removed", str(e)[:120])
        STATE["done"] = i + 1
    STATE.update(phase="idle", current="")
    return {"deleted": done, "freed": freed, "failed": failed}


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PC Cleaner</title>
<style>
:root{--bg:#f6f7f4;--ink:#1d2320;--mute:#68716b;--line:#d9ddd6;--card:#fff;--accent:#1f6f54;--warn:#a4412b}
@media (prefers-color-scheme:dark){:root{--bg:#141815;--ink:#e6ebe6;--mute:#93a097;--line:#2a312c;--card:#1b211d;--accent:#5cc79b;--warn:#e58a72}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:32px 20px 120px}
h1{font-size:2rem;margin:0 0 4px;letter-spacing:-.02em}p.sub{color:var(--mute);margin:0 0 24px}
button{font:inherit;border-radius:8px;border:1px solid var(--line);padding:10px 18px;background:var(--card);color:var(--ink);cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}button.danger{background:var(--warn);color:#fff;border-color:var(--warn)}
button:disabled{opacity:.5;cursor:default}button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.cat{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 12px}
summary{display:flex;gap:12px;align-items:center;padding:14px 16px;cursor:pointer;list-style:none}
summary .t{flex:1}summary b{display:block}summary span.d{color:var(--mute);font-size:.9rem}
.size{font-variant-numeric:tabular-nums;font-weight:600}
.files{border-top:1px solid var(--line);max-height:320px;overflow:auto}
.f{display:flex;gap:10px;padding:6px 16px;font-size:.85rem;border-bottom:1px solid var(--line)}
.f:last-child{border:0}.f .p{flex:1;word-break:break-all;color:var(--mute)}
bar,.bar{position:fixed;left:0;right:0;bottom:0;background:var(--card);border-top:1px solid var(--line);padding:14px 20px;display:flex;gap:16px;align-items:center;justify-content:center}
.note{background:var(--card);border-left:4px solid var(--accent);padding:12px 16px;margin:0 0 20px;border-radius:0 8px 8px 0;font-size:.92rem}
#status{color:var(--mute)}
</style></head><body><main>
<h1>PC Cleaner</h1>
<p class="sub">Scans for junk, shows you everything, and only removes what you tick. Items go to the Recycle Bin (Windows) or Trash (Mac / Linux), so you can restore them.</p>
<p class="sub" id="device"></p>
<div class="note">Protected and never listed: Minecraft and mod folders, launchers, Steam and other game libraries, OBS, video and creator tools, password stores. Add your own words to <code id="keep"></code>.</div>
<button class="primary" id="scan">Scan this PC</button> <a href="/protect" target="_blank" style="color:var(--accent);margin-left:12px">Choose files to protect</a> <a href="/activity" target="_blank" style="color:var(--accent);margin-left:12px">Open activity page</a> <span id="status"></span>
<div id="out" style="margin-top:20px"></div>
</main>
<div class="bar"><span id="sel">Nothing selected</span><button class="danger" id="del" disabled>Move selected to Recycle Bin / Trash</button></div>
<script>
const TOKEN="__TOKEN__";let DATA={};
const fmt=n=>{const u=["B","KB","MB","GB"];let i=0;while(n>=1024&&i<3){n/=1024;i++}return n.toFixed(i?1:0)+" "+u[i]};
const esc=s=>s.replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function api(path,body){const r=await fetch(path,{method:"POST",headers:{"X-Token":TOKEN,"Content-Type":"application/json"},body:JSON.stringify(body||{})});return r.json()}
function update(){let n=0,s=0;document.querySelectorAll(".fc:checked").forEach(c=>{n++;s+=+c.dataset.size});
 document.getElementById("sel").textContent=n?`${n} files selected - ${fmt(s)}`:"Nothing selected";document.getElementById("del").disabled=!n}
function render(){const out=document.getElementById("out");out.innerHTML="";
 Object.entries(DATA).forEach(([cat,v],ci)=>{if(!v.files.length)return;
  const d=document.createElement("details");d.className="cat";
  d.innerHTML=`<summary><input type="checkbox" class="cc" data-c="${ci}" ${v.checked?"checked":""} aria-label="Select all in ${esc(cat)}"><div class="t"><b>${esc(cat)}</b><span class="d">${esc(v.description)}</span></div><span class="size">${v.files.length} files - ${fmt(v.total)}</span></summary><div class="files">${v.files.map(f=>`<label class="f"><input type="checkbox" class="fc" data-c="${ci}" data-size="${f.size}" data-path="${esc(f.path)}" ${v.checked?"checked":""}><span class="p">${esc(f.path)}</span><span class="size">${fmt(f.size)}</span></label>`).join("")}</div>`;
  out.appendChild(d)});
 if(!out.children.length)out.innerHTML="<p>Nothing to clean up. Your PC looks tidy.</p>";
 document.querySelectorAll(".cc").forEach(c=>{c.addEventListener("click",e=>e.stopPropagation());c.addEventListener("change",()=>{document.querySelectorAll(`.fc[data-c="${c.dataset.c}"]`).forEach(x=>x.checked=c.checked);update()})});
 document.querySelectorAll(".fc").forEach(c=>c.addEventListener("change",update));update()}
document.getElementById("scan").onclick=async()=>{const st=document.getElementById("status");st.textContent="Scanning... this can take a minute.";
 const r=await api("/api/scan");DATA=r.results;st.textContent=`Done. ${r.skipped} files skipped because they look like gaming or creator files.`;render()};
document.getElementById("del").onclick=async()=>{const paths=[...document.querySelectorAll(".fc:checked")].map(c=>c.dataset.path);
 if(!confirm(`Move ${paths.length} files to the Recycle Bin / Trash?`))return;
 const r=await api("/api/delete",{paths});document.getElementById("status").textContent=`Moved ${r.deleted} files (${fmt(r.freed)}) to the Recycle Bin / Trash. ${r.failed.length} could not be removed (in use or protected).`;
 document.getElementById("scan").click()};
document.getElementById("keep").textContent=window.KEEP||"";document.getElementById("device").textContent="Detected: "+window.DEVICE+". The scan only looks in this system's junk locations.";
</script></body></html>"""


PROTECT_PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PC Cleaner - Protect files</title>
<style>
:root{--bg:#f6f7f4;--ink:#1d2320;--mute:#68716b;--line:#d9ddd6;--card:#fff;--accent:#1f6f54;--warn:#a4412b}
@media (prefers-color-scheme:dark){:root{--bg:#141815;--ink:#e6ebe6;--mute:#93a097;--line:#2a312c;--card:#1b211d;--accent:#5cc79b;--warn:#e58a72}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:980px;margin:0 auto;padding:32px 20px 120px}
h1{font-size:2rem;margin:0 0 4px;letter-spacing:-.02em}p.sub{color:var(--mute);margin:0 0 16px}a{color:var(--accent)}
.note{background:var(--card);border-left:4px solid var(--accent);padding:12px 16px;margin:0 0 16px;border-radius:0 8px 8px 0;font-size:.92rem}
input[type=search]{font:inherit;width:100%;max-width:420px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);margin-bottom:14px}
button{font:inherit;border-radius:8px;border:1px solid var(--line);padding:10px 18px;background:var(--card);color:var(--ink);cursor:pointer}
button.primary{background:var(--accent);color:#fff;border-color:var(--accent)}button:disabled{opacity:.5}
button:focus-visible,input:focus-visible,summary:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
details.sec{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 12px}
details.sec>summary{padding:14px 16px;cursor:pointer;font-weight:600;list-style:none}
details.sec>summary span{color:var(--mute);font-weight:400;font-size:.9rem;margin-left:8px}
.rows{border-top:1px solid var(--line)}
.row{display:flex;gap:10px;align-items:flex-start;padding:8px 16px;border-bottom:1px solid var(--line);font-size:.9rem}
.row:last-child{border-bottom:0}.row .main{flex:1;min-width:0}.row .nm{font-weight:600;word-break:break-all}
.row .meta{color:var(--mute);font-size:.82rem;word-break:break-all}.row .why{font-size:.85rem}
.size{font-variant-numeric:tabular-nums;white-space:nowrap;color:var(--mute)}
.badge{font-size:.75rem;border:1px solid var(--line);border-radius:6px;padding:1px 6px;color:var(--accent);margin-left:6px}
.exp{padding:2px 8px;font-size:.8rem}.kids{margin-left:26px;border-left:2px solid var(--line)}
.bar{position:fixed;left:0;right:0;bottom:0;background:var(--card);border-top:1px solid var(--line);padding:14px 20px;display:flex;gap:16px;align-items:center;justify-content:center;flex-wrap:wrap}
#status{color:var(--mute)}
</style></head><body><main>
<h1>Protect your files</h1>
<p class="sub">Look through what the scan found and tick anything you want the cleaner to never touch. <a href="/">Back to scanner</a></p>
<div class="note">This page only looks. It does not delete, move, or change anything, and nothing leaves this computer. It starts scanning your personal folders by itself when you open it. The only thing it saves is the list of items you tick, in <code>__SAVEFILE__</code>.</div>
<div id="state" class="sub">Scanning your folders...</div>
<input type="search" id="q" placeholder="Filter by name or type" aria-label="Filter the list" hidden>
<div id="out"></div>
</main>
<div class="bar"><span id="count">0 items protected</span><button class="primary" id="save" disabled>Save protected list</button><span id="status"></span></div>
<script>
const TOKEN="__TOKEN__";let SEP="/",sel=new Set(),saved=new Set(),dirty=false;
const $=id=>document.getElementById(id);
const fmt=(n,a)=>{if(n==null)return"-";const u=["B","KB","MB","GB"];let i=0;while(n>=1024&&i<3){n/=1024;i++}return(a?"over ":"")+n.toFixed(i?1:0)+" "+u[i]};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const api=async(p,b)=>(await fetch(p,{method:"POST",headers:{"X-Token":TOKEN,"Content-Type":"application/json"},body:JSON.stringify(b||{})})).json();
const covered=p=>{for(const s of sel){if(p!==s&&(p.startsWith(s+SEP)))return true}return false};
function row(e){
 const cov=covered(e.path),on=sel.has(e.path)||cov||e.builtin,lock=cov||e.builtin;
 return `<div class="rowwrap"><div class="row" data-name="${esc((e.name+" "+e.kind).toLowerCase())}">
 <input type="checkbox" class="pc" data-builtin="${e.builtin?1:0}" data-path="${esc(e.path)}" ${on?"checked":""} ${lock?"disabled":""} aria-label="Protect ${esc(e.name)}">
 <div class="main"><div class="nm">${esc(e.name)}${e.builtin?'<span class="badge">always protected</span>':""}${cov?'<span class="badge">inside a protected folder</span>':""}</div>
 <div class="why">${esc(e.why)}</div><div class="meta">${esc(e.path)}${e.modified?" - changed "+esc(e.modified):""}</div></div>
 <span class="size">${fmt(e.size,e.approx)}</span>
 ${e.is_dir?`<button class="exp" data-path="${esc(e.path)}" aria-expanded="false">Open</button>`:""}</div><div class="kids" hidden></div></div>`}
function render(data){
 SEP=data.sep;saved=new Set(data.saved);sel=new Set(data.saved);
 $("state").textContent=data.sections.length?"Tick what you want kept safe, then save.":"Nothing found in your personal folders.";
 $("q").hidden=false;
 $("out").innerHTML=data.sections.map(s=>`<details class="sec" open><summary>${esc(s.name)}<span>${s.entries.length} items</span></summary><div class="rows">${s.entries.map(row).join("")}</div></details>`).join("");
 update()}
function update(){$("count").textContent=sel.size+" item"+(sel.size===1?"":"s")+" protected";
 $("save").disabled=!dirty;
 document.querySelectorAll(".pc").forEach(c=>{if(c.dataset.builtin==="1")return;const p=c.dataset.path,cov=covered(p);c.checked=sel.has(p)||cov;c.disabled=cov})}
document.addEventListener("change",e=>{if(!e.target.classList.contains("pc"))return;const p=e.target.dataset.path;
 e.target.checked?sel.add(p):sel.delete(p);dirty=true;update()});
document.addEventListener("click",async e=>{const b=e.target.closest(".exp");if(!b)return;
 const kids=b.closest(".rowwrap").querySelector(".kids");
 if(!kids.hidden){kids.hidden=true;b.textContent="Open";b.setAttribute("aria-expanded","false");return}
 b.textContent="Loading...";const r=await api("/api/children",{path:b.dataset.path});
 kids.innerHTML=(r.entries||[]).map(row).join("")||'<div class="row">Empty folder</div>';kids.hidden=false;b.textContent="Close";b.setAttribute("aria-expanded","true");update()});
$("q").addEventListener("input",()=>{const q=$("q").value.toLowerCase();document.querySelectorAll(".rowwrap").forEach(w=>{const r=w.querySelector(".row");w.hidden=!!q&&!r.dataset.name.includes(q)})});
$("save").onclick=async()=>{const r=await api("/api/protect",{paths:[...sel]});dirty=false;$("status").textContent=`Saved. ${r.saved} items are protected.`;update()};
api("/api/important").then(render).catch(()=>{$("state").textContent="Could not scan. Is pc_cleaner.py still running?"});
</script></body></html>"""


ACTIVITY_PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>PC Cleaner - Activity</title>
<style>
:root{--bg:#f6f7f4;--ink:#1d2320;--mute:#68716b;--line:#d9ddd6;--card:#fff;--accent:#1f6f54;--warn:#a4412b;--busy:#b7791f}
@media (prefers-color-scheme:dark){:root{--bg:#141815;--ink:#e6ebe6;--mute:#93a097;--line:#2a312c;--card:#1b211d;--accent:#5cc79b;--warn:#e58a72;--busy:#e3b341}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Segoe UI",system-ui,sans-serif}
main{max-width:1100px;margin:0 auto;padding:32px 20px 60px}
h1{font-size:2rem;margin:0 0 4px;letter-spacing:-.02em}p.sub{color:var(--mute);margin:0 0 20px}a{color:var(--accent)}
.status{background:var(--card);border:1px solid var(--line);border-left:6px solid var(--accent);border-radius:10px;padding:16px 20px;margin-bottom:16px}
.status.busy{border-left-color:var(--busy)}.status b{font-size:1.15rem}
.cur{color:var(--mute);font-size:.9rem;word-break:break-all;margin-top:4px;min-height:1.4em}
progress{width:100%;height:10px;margin-top:10px;accent-color:var(--accent)}
.sum{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.sum div{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 16px;min-width:150px}
.sum b{display:block;font-size:1.4rem;font-variant-numeric:tabular-nums}.sum span{color:var(--mute);font-size:.85rem}
input[type=search]{font:inherit;width:100%;max-width:420px;padding:9px 12px;border-radius:8px;border:1px solid var(--line);background:var(--card);color:var(--ink);margin-bottom:12px}
input:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}
table{border-collapse:collapse;width:100%;font-size:.88rem}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{position:sticky;top:0;background:var(--card);color:var(--mute);font-weight:600}
td.loc{word-break:break-all;color:var(--mute);min-width:220px}td.what{min-width:260px}
td.n{font-weight:600;word-break:break-all}.ok{color:var(--accent)}.bad{color:var(--warn)}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.empty{padding:28px;color:var(--mute);text-align:center}
</style></head><body><main>
<h1>Activity</h1>
<p class="sub">Every file the cleaner removes appears here with its name, where it was, and what it was doing on your PC. <a href="/">Back to scanner</a></p>
<div class="status" id="box"><b id="phase">Loading...</b><div class="cur" id="cur"></div><progress id="prog" value="0" max="1" hidden></progress></div>
<div class="sum"><div><b id="n-ok">0</b><span>files moved to Recycle Bin / Trash</span></div><div><b id="n-size">0 B</b><span>space freed</span></div><div><b id="n-bad">0</b><span>not removed</span></div></div>
<input type="search" id="q" placeholder="Search by name, folder, or type" aria-label="Search the log">
<div class="wrap"><table><thead><tr><th>Time</th><th>File name</th><th>Location</th><th>Size</th><th>What it is and what it was doing</th><th>Result</th></tr></thead><tbody id="rows"></tbody></table><div class="empty" id="empty">Nothing has been removed yet. Scan and delete from the main page, then come back here.</div></div>
<p class="sub" style="margin-top:14px">A copy of this list is saved to <code>__LOGFILE__</code></p>
</main><script>
const TOKEN="__TOKEN__";let last=-1,lastQ="";
const fmt=n=>{const u=["B","KB","MB","GB"];let i=0;while(n>=1024&&i<3){n/=1024;i++}return n.toFixed(i?1:0)+" "+u[i]};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const $=id=>document.getElementById(id);
function draw(d){
 const busy=d.phase!=="idle";$("box").className="status"+(busy?" busy":"");
 $("phase").textContent=d.phase==="scanning"?"Scanning: reading folders, nothing is being changed":d.phase==="deleting"?`Removing files: ${d.done} of ${d.total}`:"Idle: not touching any files";
 $("cur").textContent=busy&&d.current?d.current:"";
 const p=$("prog");p.hidden=d.phase!=="deleting";if(!p.hidden){p.max=Math.max(d.total,1);p.value=d.done}
 const ok=d.log.filter(e=>e.status.startsWith("Moved")),bad=d.log.length-ok.length;
 $("n-ok").textContent=ok.length;$("n-bad").textContent=bad;$("n-size").textContent=fmt(ok.reduce((a,e)=>a+e.size,0));
 const q=$("q").value.toLowerCase();if(d.log.length===last&&q===lastQ)return;last=d.log.length;lastQ=q;
 const rows=d.log.slice().reverse().filter(e=>!q||(e.name+e.folder+e.what+e.category).toLowerCase().includes(q)).slice(0,1500);
 $("rows").innerHTML=rows.map(e=>`<tr><td class="num">${esc(e.time)}</td><td class="n">${esc(e.name)}</td><td class="loc">${esc(e.folder)}</td><td class="num">${fmt(e.size)}</td><td class="what">${esc(e.what)}</td><td class="${e.status.startsWith("Moved")?"ok":"bad"}">${esc(e.status)}${e.error?"<br><small>"+esc(e.error)+"</small>":""}</td></tr>`).join("");
 $("empty").hidden=rows.length>0}
async function poll(){try{const r=await fetch("/api/activity",{method:"POST",headers:{"X-Token":TOKEN}});draw(await r.json())}catch(e){$("phase").textContent="The cleaner is no longer running. Start pc_cleaner.py again."}}
$("q").addEventListener("input",()=>{last=-1;poll()});poll();setInterval(poll,1000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _local(self):
        host = self.headers.get("Host", "")
        return host.startswith(("127.0.0.1", "localhost"))

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._local() or self.path not in ("/", "/activity", "/protect"):
            return self._send(404, "Not found", "text/plain")
        if self.path == "/protect":
            return self._send(200, PROTECT_PAGE.replace("__TOKEN__", TOKEN).replace("__SAVEFILE__", str(PROTECT_FILE)), "text/html")
        if self.path == "/activity":
            page = ACTIVITY_PAGE.replace("__TOKEN__", TOKEN).replace("__LOGFILE__", str(LOG_FILE))
            return self._send(200, page, "text/html")
        page = (PAGE.replace("__TOKEN__", TOKEN).replace("window.KEEP||\"\"", json.dumps(str(USER_KEEP_FILE)))
                .replace("window.DEVICE", json.dumps(device_label())))
        self._send(200, page, "text/html")

    def do_POST(self):
        if not self._local() or self.headers.get("X-Token") != TOKEN:
            return self._send(403, '{"error":"forbidden"}')
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        if self.path == "/api/important":
            return self._send(200, json.dumps(important_scan()))
        if self.path == "/api/children":
            d = body.get("path", "")
            if not isinstance(d, str) or not os.path.isdir(d) or not inside_home(d):
                return self._send(400, '{"error":"not allowed"}')
            return self._send(200, json.dumps({"entries": list_entries(d, limit=300)}))
        if self.path == "/api/protect":
            return self._send(200, json.dumps({"saved": save_protected(body.get("paths", []))}))
        if self.path == "/api/activity":
            return self._send(200, json.dumps({k: STATE[k] for k in ("phase", "current", "done", "total", "log")}))
        if self.path == "/api/scan":
            results, skipped = scan()
            STATE["allowed"] = {f["path"] for c in results.values() for f in c["files"]}
            STATE["cat"] = {f["path"]: name for name, c in results.items() for f in c["files"]}
            return self._send(200, json.dumps({"results": results, "skipped": skipped}))
        if self.path == "/api/delete":
            return self._send(200, json.dumps(delete(body.get("paths", []))))
        self._send(404, "{}")


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"PC Cleaner detected: {device_label()}")
    print(f"PC Cleaner running at {url}  (press Ctrl+C to stop)")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
