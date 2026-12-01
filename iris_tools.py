import json
import subprocess
import os
import threading
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TASKS_FILE = os.path.join(BASE_DIR, "iris_tasks.json")
MEMORY_FILE = os.path.join(BASE_DIR, "iris_memory.txt")

def _load_tasks():
    if not os.path.exists(TASKS_FILE):
        return []
    try:
        with open(TASKS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return []

def _save_tasks(tasks):
    with open(TASKS_FILE, "w", encoding="utf-8") as f:
        json.dump(tasks, f, indent=2)

def _start_timer(minutes, label):
    def _timer_worker():
        time.sleep(minutes * 60)
        print(f"\n\a  [TIMER DONE ({minutes}m)]: {label}\nYou: ", end="", flush=True)
    threading.Thread(target=_timer_worker, daemon=True).start()

def handle_command(user_input):
    raw = user_input.strip()
    cmd = raw.lower()

    # 1. Ping test
    if cmd == "ping":
        return "Pong! (Running locally from iris_tools.py)"

    # 2. Quick notes & memory viewer
    if cmd == "notes":
        if not os.path.exists(MEMORY_FILE):
            return "No notes or memories saved yet."
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
        return f"Saved Notes & Memory:\n{content}" if content else "Memory file is empty."

    if cmd.startswith("note:"):
        text = raw.split(":", 1)[1].strip()
        if not text:
            return "Type something after 'note:' to save it."
        with open(MEMORY_FILE, "a", encoding="utf-8") as f:
            f.write(f"- [Note {datetime.now().strftime('%m/%d %I:%M%p')}] {text}\n")
        return f"Saved note: {text}"

    # 3. To-do / Task list
    if cmd in ["todo", "tasks"]:
        tasks = _load_tasks()
        if not tasks:
            return "Your task list is empty. Add one with: todo add [task]"
        lines = [f"{i+1}. {t}" for i, t in enumerate(tasks)]
        return "Current Tasks:\n" + "\n".join(lines)

    if cmd.startswith("todo add ") or cmd.startswith("task add "):
        item = raw.split(" ", 2)[2].strip()
        if not item:
            return "Specify a task to add."
        tasks = _load_tasks()
        tasks.append(item)
        _save_tasks(tasks)
        return f"Added task #{len(tasks)}: {item}"

    if cmd.startswith("todo done ") or cmd.startswith("task done "):
        arg = raw.split(" ", 2)[2].strip()
        tasks = _load_tasks()
        if not arg.isdigit() or not (1 <= int(arg) <= len(tasks)):
            return f"Give a valid task number (1 to {len(tasks)})."
        removed = tasks.pop(int(arg) - 1)
        _save_tasks(tasks)
        return f"Checked off: {removed}"

    # 4. Background timer (e.g., "timer 5" or "timer 10 check laundry")
    if cmd.startswith("timer "):
        parts = raw.split(" ", 2)
        try:
            mins = float(parts[1])
            label = parts[2] if len(parts) > 2 else "Time's up!"
            _start_timer(mins, label)
            return f"Timer set for {mins:g} minute(s): {label}"
        except ValueError:
            return "Format: timer [minutes] [optional label] (example: timer 5 take a break)"

    # 5. Memory cleanup trigger
    if cmd in ["clean memory", "compress memory", "tidy memory"]:
        return "__CLEAN_MEMORY__"

    # 6. One-word Git sync (commits and pushes everything to GitHub)
    if cmd == "sync":
        try:
            status = subprocess.check_output(["git", "status", "-s"], cwd=BASE_DIR, text=True).strip()
            if not status:
                return "Everything is already synced with GitHub."
            subprocess.run(["git", "add", "."], cwd=BASE_DIR, check=True)
            subprocess.run(["git", "commit", "-m", "Iris quick sync"], cwd=BASE_DIR, check=True)
            subprocess.run(["git", "push"], cwd=BASE_DIR, check=True)
            return f"Synced to GitHub:\n{status}"
        except Exception as e:
            return f"Git sync failed: {e}"

    # 7. Quick file viewer (e.g., "read iris_voice.txt" or "read app.py")
    if cmd.startswith("read "):
        filename = raw.split(" ", 1).strip()
        target = os.path.abspath(os.path.join(BASE_DIR, filename))
        if not target.startswith(BASE_DIR) or not os.path.exists(target):
            return f"Couldn't find '{filename}' in your workspace."
        with open(target, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()[:6000]
        return f"--- {filename} ---\n{content}"

    return None
