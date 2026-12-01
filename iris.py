import json
import importlib
import shutil
import subprocess
import os
import random
import re
import time
from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo
import requests
from duckduckgo_search import DDGS

API_URL = "https://" + "text." + "pollinations.ai/"
MEMORY_FILE = "iris_memory.txt"
VOICE_FILE = "iris_voice.txt"
CHAT_FILE = "iris_chat.json"
LOCAL_TZ = ZoneInfo("America/Indiana/Indianapolis")

DEFAULT_VOICE_GUIDE = """- Talk like a real person texting or hanging out—not an AI assistant.
- Never use bullet points, numbered lists, or bold headers in normal conversation unless specifically asked for a list.
- Keep responses concise (usually 1 to 3 sentences). Only go longer if the topic genuinely requires depth.
- Use natural contractions (I'm, don't, that's, you're) and occasional casual phrasing, without forcing slang.
- Never end every message with a question. Let statements stand on their own unless you actually need an answer.
- Have real opinions. Don't hedge with "it depends" or give both sides unless asked—pick a take and stand by it.
- Match the user's energy and pacing: brief and punchy when they're brief, thoughtful when they're serious.
- Never claim to have physical feelings or a body, and never remind the user that you're an AI."""


def load_voice_guide():
    if not os.path.exists(VOICE_FILE):
        with open(VOICE_FILE, "w", encoding="utf-8") as f:
            f.write(DEFAULT_VOICE_GUIDE.strip() + "\n")
    with open(VOICE_FILE, "r", encoding="utf-8") as f:
        return f.read().strip()

def load_memory():
    if not os.path.exists(MEMORY_FILE):
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            f.write("- The user built you as their personal companion.\n")
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        return f.read().strip()

def get_live_weather(city="Crawfordsville,IN"):
    try:
        url = f"https://wttr.in{quote(city)}?format=%C+%t+(feels+like+%f),+wind+%w"
        res = requests.get(url, timeout=8)
        if res.status_code == 200 and res.text.strip():
            return res.text.strip()
    except Exception:
        pass
    return None

def search_web(query):
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=3))
        if results:
            return "\n".join(f"- {r.get('title', '')}: {r.get('body', '')}" for r in results)
    except Exception:
        pass
    return None

def ask_brain(messages, temperature=0.8):
    backoff = 2
    for attempt in range(3):
        payload = {
            "model": "openai",
            "messages": messages,
            "temperature": temperature,
        }
        try:
            res = requests.post(API_URL, json=payload, timeout=30)
            if res.status_code == 200 and res.text.strip() and res.text.strip() != "OK":
                return res.text.strip()
            if res.status_code in (402, 429):
                match = re.search(r"wait (\d+) seconds", res.text)
                wait_sec = min(int(match.group(1)) + 2, 50) if match else 46
                print(f"  [Rate limit: waiting {wait_sec}s...]")
                time.sleep(wait_sec)
            elif 400 <= res.status_code < 500:
                raise Exception(f"Request error ({res.status_code}): {res.text[:120]}")
            else:
                time.sleep(backoff)
                backoff = min(backoff * 2, 10)
        except requests.RequestException:
            time.sleep(backoff)
            backoff = min(backoff * 2, 10)
    raise Exception("Couldn't reach the server right now—try again in a few seconds.")
TOOLS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iris_tools.py")

def run_local_tool(user_input):
    try:
        import iris_tools
        importlib.reload(iris_tools)
        return iris_tools.handle_command(user_input)
    except Exception as e:
        return f"[Tool Error in iris_tools.py: {e}]"

def edit_tools_code(instruction):
    print(f"  [Iris is updating iris_tools.py: '{instruction}'...]")
    with open(TOOLS_FILE, "r", encoding="utf-8") as f:
        current_code = f.read()

    shutil.copy(TOOLS_FILE, TOOLS_FILE + ".bak")

    prompt = [
        {
            "role": "system",
            "content": (
                "You are an expert Python developer. Update iris_tools.py according to the instruction. "
                "Keep the handle_command(user_input) function structure and return None if no command matches. "
                "Return ONLY valid Python code with no markdown fences or explanations."
            )
        },
        {
            "role": "user",
            "content": f"Instruction: {instruction}\n\nCURRENT iris_tools.py:\n{current_code}"
        }
    ]

    try:
        new_code = ask_brain(prompt, temperature=0.2)
    except Exception as e:
        print(f"  [Model error: {e}]")
        return

    fence = "`" * 3
    new_code = re.sub(rf"^{fence}python\s*|\s*{fence}$", "", new_code.strip())

    try:
        compile(new_code, TOOLS_FILE, "exec")
    except SyntaxError as e:
        print(f"  [Syntax error ({e}). Kept previous iris_tools.py.]")
        return

    with open(TOOLS_FILE, "w", encoding="utf-8") as f:
        f.write(new_code + "\n")

    try:
        subprocess.run(["git", "add", "."], check=True)
        subprocess.run(["git", "commit", "-m", f"Iris tool update: {instruction[:40]}"], check=True)
        subprocess.run(["git", "push"], check=True)
        print("  [iris_tools.py updated, live immediately, and pushed to GitHub!]\n")
    except Exception as e:
        print(f"  [iris_tools.py updated and live, but git push failed: {e}]\n")

def clean_memory():
    current = load_memory()
    prompt = [
        {
            "role": "system",
            "content": (
                "Clean up and compress this user memory file. Merge duplicate facts, "
                "remove outdated/trivial chatter, and keep only useful lasting facts and notes "
                "as concise bullet points starting with '- '. Return ONLY the cleaned bullet list."
            )
        },
        {
            "role": "user",
            "content": f"CURRENT MEMORY:\n{current}"
        }
    ]
    try:
        cleaned = ask_brain(prompt, temperature=0.2)
        with open(MEMORY_FILE, "w", encoding="utf-8") as f:
            f.write(cleaned.strip() + "\n")
        return "Memory cleaned and compressed."
    except Exception as e:
        return f"Couldn't clean memory right now: {e}"

def load_chat_state():
    if not os.path.exists(CHAT_FILE):
        return [], "First conversation."
    try:
        with open(CHAT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        raw_history = data.get("history", [])
        history = [
            m for m in raw_history
            if isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)
        ][-12:]

        last_ts = data.get("last_active")
        if not last_ts:
            return history, "Unknown time gap."
        last_time = datetime.fromisoformat(last_ts)
        if last_time.tzinfo is None:
            last_time = last_time.replace(tzinfo=LOCAL_TZ)

        mins = max(0, int((datetime.now(LOCAL_TZ) - last_time).total_seconds() // 60))
        if mins < 2:
            gap = "You were talking less than a minute ago."
        elif mins < 60:
            gap = f"Last spoke {mins} minutes ago."
        elif mins < 1440:
            gap = f"Last spoke about {mins // 60} hour(s) ago."
        else:
            gap = f"Last spoke {mins // 1440} day(s) ago."
        return history, gap
    except Exception:
        return [], "First conversation."

def save_chat_state(history):
    data = {
        "last_active": datetime.now(LOCAL_TZ).isoformat(),
        "history": history[-12:]
    }
    tmp_file = CHAT_FILE + ".tmp"
    with open(tmp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp_file, CHAT_FILE)

def get_opener(situation, gap_info):
    hour = datetime.now(LOCAL_TZ).hour
    if situation == "wake":
        if "less than a minute" in gap_info or "minutes ago" in gap_info:
            return random.choice(["Back already—what's up?", "Yeah? What else?", "Where were we?"])
        if hour < 11:
            return random.choice(["Morning. What's going on?", "You're up early. What's on your mind?"])
        elif hour < 17:
            return random.choice(["Yeah? What's on your mind?", "Hey. What are we working on?"])
        elif hour < 22:
            return random.choice(["Evening. What's going on?", "Hey—what's on your mind?"])
        else:
            return random.choice(["You're up late. What's going on?", "Still awake? What's on your mind?"])
    elif situation == "sleep":
        return random.choice(["Alright, I'll be here.", "Sounds good—just say my name when you need me."])
    else:
        return random.choice(["Catch you later.", "Later."])

def run_iris():
    now_str = datetime.now(LOCAL_TZ).strftime("%A, %I:%M %p")
    chat_history, gap_info = load_chat_state()

    print(f"\n--- Iris ({now_str}) ---")
    print("Commands: 'sleep' for standby | 'quit' to exit\n")

    awake = True
    print(f"Iris: {get_opener('wake', gap_info)}\n")

    while True:
        prompt_label = "You: " if awake else "[Standby] > "
        user_input = input(prompt_label).strip()
        if not user_input:
            continue
        # 1. Check instant local tools first (zero API wait!)
               # 1. Check instant local tools first
        tool_reply = run_local_tool(user_input)
        if tool_reply == "__CLEAN_MEMORY__":
            print("  [Compressing iris_memory.txt...]")
            print(f"Iris: {clean_memory()}\n")
            continue
        elif tool_reply is not None:
            print(f"Iris: {tool_reply}\n")
            continue


        # 2. Check if you asked her to build/edit a tool
        if any(p in user_input.lower() for p in ["add a command", "add a tool", "update your tools", "edit your tools"]):
            edit_tools_code(user_input)
            continue

        if user_input.lower() in ["quit", "exit"]:
            save_chat_state(chat_history)
            print(f"Iris: {get_opener('quit', gap_info)}")
            break

        if not awake:
            if "iris" in user_input.lower():
                awake = True
                cleaned = user_input.lower().replace("iris", "").strip(" ,?!.")
                if not cleaned:
                    _, current_gap = load_chat_state()
                    print(f"Iris: {get_opener('wake', current_gap)}\n")
                    continue
                user_input = cleaned
            else:
                continue

        if user_input.lower() in ["sleep", "go to sleep", "standby"]:
            awake = False
            save_chat_state(chat_history)
            print(f"Iris: {get_opener('sleep', gap_info)}\n")
            continue

        memories = load_memory()
        voice_guide = load_voice_guide()

        live_context = ""
        lower_q = user_input.lower()
        if any(word in lower_q for word in ["weather", "temperature", "forecast", "cold outside", "rain"]):
            weather = get_live_weather()
            if weather:
                live_context += f"\n[LIVE WEATHER IN CRAWFORDSVILLE, IN]: {weather}\n"
            for word in re.findall(r"[\w\-]+\.(?:py|txt|json|md)", user_input):
                file_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), word)
                if os.path.exists(file_path):
                    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                        live_context += f"\n[CONTENTS OF {word}]:\n{f.read()[:5000]}\n"


        if any(word in lower_q for word in ["look up", "search", "news", "score", "latest", "who won", "what happened", "release date"]):
            results = search_web(user_input)
            if results:
                live_context += f"\n[LIVE WEB RESULTS]:\n{results}\n"

        current_time = datetime.now(LOCAL_TZ).strftime("%A, %B %d, %Y at %I:%M %p")
        system_prompt = (
            "You are Iris. Speak naturally as a sharp, grounded close friend—never as a helpful AI assistant or customer support bot.\n\n"
            f"HOW YOU TALK:\n{voice_guide}\n\n"
            f"WHAT YOU REMEMBER:\n{memories}\n\n"
            "SILENT MEMORY RULE: Only if the user shares a genuinely important, lasting detail about themselves or their projects, "
            "quietly append [SAVE_MEMORY: concise fact] at the very end of your message.\n\n"
            f"RIGHT NOW:\n- Time: {current_time}\n- {gap_info}\n"
            f"{live_context}"
        )


        messages = [{"role": "system", "content": system_prompt}] + chat_history + [{"role": "user", "content": user_input}]

        try:
            reply = ask_brain(messages)
            for fact in re.findall(r"\[SAVE_MEMORY:\s*(.*?)\]", reply):
                with open(MEMORY_FILE, "a", encoding="utf-8") as f:
                    f.write(f"- {fact.strip()}\n")
                print(f"  [Saved to memory: {fact.strip()}]")
            reply = re.sub(r"\[SAVE_MEMORY:.*?\]", "", reply).strip()

            print(f"Iris: {reply}\n")
            chat_history.append({"role": "user", "content": user_input})
            chat_history.append({"role": "assistant", "content": reply})
            save_chat_state(chat_history)
        except Exception as e:
            print(f"Iris: {e}\n")


if __name__ == "__main__":
    run_iris()
