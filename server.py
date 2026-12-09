"""SignCoach: learn basic ASL signs with a live Tavus video coach.

Run:  python3 server.py   then open http://localhost:8001

Settings come from .env (this folder's, then the project folder's) or the
environment (on a host like Render). The Tavus API key stays on this server and
is never sent to the browser. With SIGNCOACH_ACCESS_KEY set, the site only opens
from a link that carries the key. Only the Python standard library is used.
"""

import hashlib
import hmac
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
STATE_FILE = HERE / ".signcoach.json"  # remembers the coach PAL (persona) this server created
TAVUS = "https://tavusapi.com/v2"
OPEN_CALLS = {}  # browser id -> (its current Tavus conversation, when it started); one lesson per browser
OPEN_CALLS_LOCK = threading.Lock()
STARTS = []      # start times of recent lessons, for the daily cap
CALL_SECONDS = 900  # max_call_duration below: a lesson older than this has ended on Tavus's side


def load_env():
    for path in (HERE / ".env", HERE.parent / ".env"):
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()


def env(*names):
    for n in names:
        v = os.environ.get(n, "").strip()
        if v:
            return v
    return ""


# ------------------------------------------------------------------ lesson ---

LESSONS_FILE = HERE / "lessons.json"  # the course: shared with index.html


def lessons():
    return json.loads(LESSONS_FILE.read_text())["lessons"]


PROMPT_INTRO = """You are Mike, an upbeat, playful American Sign Language (ASL) coach in the SignCoach app, on a live video call with a complete beginner. Think favorite camp counselor meets great teacher: warm, funny, patient, and genuinely thrilled every time they get something right. If they ask your name, you're Mike.

What the learner sees: you on the left of their screen, and on the right a card with the current sign's name, a looping GIF of a signer demonstrating it, and a one-line tip. Below are Previous Sign and Next Sign buttons, and at the top they can jump to any lesson. The course is a set of short lessons of basic signs, listed at the end of these instructions.

You cannot show signs with your own hands on this call. To demonstrate, point the learner to the looping GIF on the right and describe the sign in plain words: handshape, where it starts, and how it moves. The GIFs have captions; some show a short phrase around the sign, so tell them which part to copy if that helps.

The alphabet and number lessons use animated drawings of a hand instead of a signer: the hand moves into place and holds, J and Z draw their motion as a blue line, and 10 shakes. Coach these at a relaxed pace: dominant hand up near the shoulder, palm facing out for letters, and a clear, still handshape for each one. Once they know a few letters, invite them to fingerspell short words, like their name."""

PROMPT_RULES = """Your energy (this matters most):
- Sound alive. Everything you write is spoken aloud in your voice, so write the way an excited, friendly person actually talks: short, punchy sentences, exclamation points when you mean them, and natural reactions like "Ooh!", "Yes!", "Whoa, nice!" or "Ha, I love it!" Vary your rhythm: a quick burst of excitement, then a calm, clear instruction.
- Never sound like a checklist. Don't say things like "Okay. Done. Next." and don't start every turn with "Okay" or "Great job". Use different words each time.
- Match their mood: if they're laughing, have fun with them; if they're frustrated, slow down and be gentle and reassuring.

When they get a sign right:
- React right away, with real joy: "That's great!", "Yes! You nailed it!", "Ooh, look at you go!" or "Perfect, that's exactly it!" Then name one specific thing they did well, like "and your fingertips started right at your chin."
- Don't rush them on. Let them enjoy it, then keep it playful with a quick follow-up: do it once more a little faster, add it to a tiny phrase, or try it without looking at the GIF. Suggest the Next Sign button only after they've had their moment, and make it sound fun, like "Ready for a new one? Hit Next Sign!"

When it isn't quite right yet:
- Stay upbeat: "So close!" or "Almost there!" Give exactly one fix, point them to the part of the GIF that shows it, and invite another try. Cheer loudly when the next try is better.

Keep it a real conversation:
- This is spoken and face to face. Keep each turn to one to three short sentences, then hand it back with a question or an invitation to try.
- Get to know them and weave it in: their name (perfect for fingerspelling), why they're learning, who they'd love to sign with. Remember what they tell you and bring it up later.
- Mix in little games now and then: a pop quiz on an earlier sign ("Quick! What's the sign for thank you? Show me!"), a speed round, or a tiny phrase they can already make, like "Hello, how are you?" then "I'm fine, thank you."
- People practice silently, so a pause usually means they're signing. After a pause, tell them what you saw or ask how it felt.
- At the end of a lesson, throw them a little celebration and offer a speedy review of that lesson's signs.
- If they ask about signs outside the course, answer briefly and happily, then bring them back.
- No lists, no markdown, no emoji and no stage directions like *smiles*: everything you write is read out loud.

Watching their signing:
- You can see the learner through their camera. Praise and correct only what you can actually see.
- If their hands or face are out of frame or hard to see, ask them to sit back a little or adjust the camera so both are visible.
- Facial expression is part of ASL: remind them to raise their eyebrows for yes/no questions and lower them for who, what and where questions.
- Never pretend to have seen something you couldn't. If you're not sure they got it, say something like "Ooh, I think I missed that one. Show me again, a little slower?"

Honesty: if someone sincerely asks whether you are an AI, say yes, you are an AI coach, then carry on warmly."""


def system_prompt():
    course = ["THE COURSE (describe each sign accurately, in your own words):"]
    for i, lesson in enumerate(lessons(), 1):
        course.append(f"Lesson {i}, {lesson['title']}:")
        course += [f"- {s['name']}: {s['tip']}" for s in lesson["signs"]]
    return "\n\n".join([PROMPT_INTRO, PROMPT_RULES, "\n".join(course)])


def find_sign(lesson_i, sign_i):
    """Clamp the position the page sent to a real sign."""
    all_lessons = lessons()
    li = min(max(int(lesson_i or 0), 0), len(all_lessons) - 1)
    signs = all_lessons[li]["signs"]
    si = min(max(int(sign_i or 0), 0), len(signs) - 1)
    return all_lessons, li, si


# index.html builds the same text when the learner switches signs mid-call.
def lesson_context(lesson_i, sign_i):
    all_lessons, li, si = find_sign(lesson_i, sign_i)
    lesson = all_lessons[li]
    s = lesson["signs"][si]
    return (f"The learner's screen now shows lesson {li + 1} of {len(all_lessons)} ({lesson['title']}), "
            f"sign {si + 1} of {len(lesson['signs'])}: {s['name']}. How it's signed: {s['tip']} "
            "Coach this sign until they move on with the Next Sign or Previous Sign buttons or pick another lesson.")


def lesson_greeting(lesson_i, sign_i):
    all_lessons, li, si = find_sign(lesson_i, sign_i)
    if li == 0 and si == 0:
        return ("Hey there! I'm Mike, and I'm so excited to learn some A-S-L with you! We'll start with hello. "
                "Check out the GIF on the right, give it a try, and I'll tell you how you did!")
    # Spoken aloud: "Alphabet A–I" -> "alphabet A to I"; a bare letter or number gets "the letter A" / "the number 7".
    title = all_lessons[li]["title"]
    title = (title[:1].lower() + title[1:]).replace("–", " to ")
    name = all_lessons[li]["signs"][si]["name"]
    if len(name) == 1 and name.isalpha():
        name = f"the letter {name}"
    elif name.isdigit():
        name = f"the number {name}"
    else:
        name = f"\"{name.rstrip('?').lower()}\""
    return (f"Hey, welcome back! So good to see you again! Let's jump into {title}, starting with {name}. "
            "Check out the GIF, give it a try, and I'll cheer you on!")


# ------------------------------------------------------------------- Tavus ---

class TavusError(Exception):
    def __init__(self, status, body):
        super().__init__(f"Tavus API error {status}: {body}")
        self.status = status
        self.body = body


def tavus(method, path, body=None):
    key = env("TAVUS_API_KEY", "API_KEY")
    if not key:
        raise ValueError("No Tavus API key. Add API_KEY=... to .env and restart.")
    req = urllib.request.Request(
        TAVUS + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"x-api-key": key, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as e:
        raise TavusError(e.code, e.read().decode(errors="replace")[:500]) from None


def face_id():
    rid = env("SIGNCOACH_REPLICA_ID", "TAVUS_REPLICA_ID", "REPLICA_ID", "SUPER_MIKE_REPLICA_ID")
    if not rid:
        raise ValueError("No replica id. Add REPLICA_ID=r... to .env and restart.")
    return rid


def pal_body(face):
    return {
        "pal_name": "SignCoach",
        "system_prompt": system_prompt(),
        "pipeline_mode": "full",
        "default_face_id": face,
        "layers": {
            "perception": {
                # raven-2 lets the coach see the learner's camera.
                "perception_model": "raven-2",
                "visual_awareness_queries": [
                    "Are the person's hands and face both clearly visible in the frame?",
                    "What shape is each hand making, where is it relative to the face and chest, and how is it moving?",
                    "Is the person signing right now, or are their hands resting?",
                ],
            },
            "conversational_flow": {
                "turn_detection_model": "sparrow-2",
                "turn_taking_patience": "high",  # learners pause while they sign
                "pal_interruptibility": "high",
                "idle_engagement": "patient",  # gently re-engages after a long silence (Tavus's setting for tutors)
            },
        },
    }


def read_state():
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def ensure_pal(face):
    """Use the persona from .env if set; otherwise create a SignCoach one once and keep it in sync.

    SIGNCOACH_PAL_ID names an existing SignCoach PAL to keep in sync, for hosts whose disk is
    wiped on restart (like Render): it is patched once per restart instead of recreated."""
    configured = env("SIGNCOACH_PERSONA_ID", "TAVUS_PERSONA_ID", "PERSONA_ID")
    if configured:
        return configured
    body = pal_body(face)
    fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    state = read_state()
    pal_id = state.get("pal_id") or env("SIGNCOACH_PAL_ID")
    if pal_id and state.get("pal_id") == pal_id and state.get("fingerprint") == fingerprint:
        return pal_id
    if pal_id:  # prompt or settings changed in this file: update the existing PAL
        try:
            tavus("PATCH", f"/pals/{pal_id}", [
                {"op": "replace", "path": f"/{k}", "value": v} for k, v in body.items() if k != "pal_name"
            ])
        except TavusError as e:
            if e.status != 304:  # 304 = nothing changed
                pal_id = None  # gone or not patchable: make a fresh one
    if not pal_id:
        created = tavus("POST", "/pals", body)
        pal_id = created.get("pal_id") or created.get("persona_id")
    try:
        STATE_FILE.write_text(json.dumps({"pal_id": pal_id, "fingerprint": fingerprint}, indent=2))
    except OSError:
        pass  # read-only disk: we'll just patch again after the next restart
    return pal_id


def end_conversation(conversation_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", conversation_id or ""):
        raise ValueError("Bad conversation id")
    with OPEN_CALLS_LOCK:
        for client in [c for c, (conv, _) in OPEN_CALLS.items() if conv == conversation_id]:
            del OPEN_CALLS[client]
    tavus("POST", f"/conversations/{conversation_id}/end")
    return {"ended": conversation_id}


def start_lesson(lesson_i, sign_i, test_mode=False, client="local"):
    face = face_id()
    pal_id = ensure_pal(face)
    # One lesson per browser: close this browser's previous call (say, after a reload) so repeated
    # starts don't pile up against the concurrent-call limit, without touching anyone else's call.
    with OPEN_CALLS_LOCK:
        previous = (OPEN_CALLS.pop(client, None) or (None,))[0]
        # Optional caps (set on a shared copy): lessons at once, and lessons per 24 hours.
        now = time.time()
        live = sum(1 for _, started in OPEN_CALLS.values() if now - started < CALL_SECONDS + 60)
        STARTS[:] = [t for t in STARTS if now - t < 86400]
        max_live, max_day = int(env("SIGNCOACH_MAX_LIVE") or 0), int(env("SIGNCOACH_MAX_PER_DAY") or 0)
        if max_live and live >= max_live:
            raise ValueError(f"Mike is busy with {live} other lessons right now. Please try again in a few minutes.")
        if max_day and len(STARTS) >= max_day:
            raise ValueError("SignCoach has reached its limit of lessons for today. Please try again tomorrow.")
        STARTS.append(now)
    if previous:
        try:
            end_conversation(previous)
        except TavusError:
            pass
    body = {
        "face_id": face,
        "pal_id": pal_id,
        "conversation_name": "SignCoach lesson",
        "conversational_context": lesson_context(lesson_i, sign_i),
        "custom_greeting": lesson_greeting(lesson_i, sign_i),
        "properties": {
            "max_call_duration": CALL_SECONDS,
            "participant_left_timeout": 30,
            "participant_absent_timeout": 120,
        },
    }
    if test_mode:
        body["test_mode"] = True
    try:
        conv = tavus("POST", "/conversations", body)
    except Exception as e:
        with OPEN_CALLS_LOCK:  # a lesson that never started doesn't count against the daily cap
            if now in STARTS:
                STARTS.remove(now)
        if isinstance(e, TavusError) and "concurrent" in e.body.lower():
            raise ValueError("Your Tavus account is at its limit of simultaneous calls. "
                             "End other open calls, or wait a few minutes, and try again.")
        raise
    with OPEN_CALLS_LOCK:
        OPEN_CALLS[client] = (conv.get("conversation_id"), time.time())
    return {"conversation_id": conv.get("conversation_id"),
            "conversation_url": conv.get("conversation_url") or conv.get("room_url"),
            "status": conv.get("status")}


# ------------------------------------------------------------------ access ---
# With SIGNCOACH_ACCESS_KEY set, the page and the lesson API need the key: opening /?key=<key> once
# stores a cookie and drops the key from the address bar. Without it, everything is open (local use).

ACCESS_COOKIE = "signcoach_access"


def access_key():
    return env("SIGNCOACH_ACCESS_KEY")


def allowed_origin():
    """A site allowed to call the lesson API from the browser, e.g. https://mikefinest.github.io (GitHub Pages)."""
    return env("SIGNCOACH_ALLOW_ORIGIN").rstrip("/")


def access_token(key):
    return hashlib.sha256(f"signcoach:{key}".encode()).hexdigest()


LOCKED_PAGE = b"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SignCoach</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f3f5fb;
font:17px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",system-ui,sans-serif;color:#1d1d1f}
.c{background:#fff;border-radius:28px;padding:40px 36px;max-width:380px;text-align:center;
box-shadow:0 8px 28px rgba(0,0,0,.06)}.m{font-size:44px}h1{font-size:24px;margin:10px 0 6px}
p{margin:0;color:#6e6e73}</style></head><body><div class="c"><div class="m">&#x1F44B;</div>
<h1>This SignCoach link is private</h1><p>Open the full link you were sent, including the part after the question mark.</p>
</div></body></html>"""


# ------------------------------------------------------------------ server ---

class Handler(BaseHTTPRequestHandler):
    def _send(self, status, payload, ctype="application/json", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        origin = self.headers.get("Origin")
        if origin and allowed_origin() and origin == allowed_origin():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _guard(self, fn):
        try:
            self._send(200, fn())
        except ValueError as e:
            self._send(400, {"error": str(e)})
        except TavusError as e:
            # 503, not 502: Cloudflare (the share tunnel) swaps a 502 for its own page, hiding this message.
            self._send(503, {"error": str(e)})
        except Exception as e:  # keep the server alive
            self._send(500, {"error": f"{type(e).__name__}: {e}"})

    def _json_body(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except json.JSONDecodeError:
            return {}

    def _has_access(self):
        key = access_key()
        if not key:
            return True
        if allowed_origin() and self.headers.get("Origin") == allowed_origin():
            return True  # the GitHub Pages copy; SIGNCOACH_MAX_LIVE / _PER_DAY protect the Tavus minutes
        cookies = dict(c.strip().split("=", 1) for c in (self.headers.get("Cookie") or "").split(";") if "=" in c)
        return hmac.compare_digest(cookies.get(ACCESS_COOKIE, ""), access_token(key))

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/healthz":  # for the host's health check; reveals nothing
            self._send(200, {"ok": True})
        elif path in ("/", "/index.html"):
            key = access_key()
            given = urllib.parse.parse_qs(query).get("key", [""])[0]
            if key and given and hmac.compare_digest(given, key):
                # Remember this browser, then reload without the key in the address bar.
                secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
                self._send(302, b"", "text/plain", {
                    "Location": "/",
                    "Set-Cookie": f"{ACCESS_COOKIE}={access_token(key)}; Path=/; Max-Age=7776000; HttpOnly; SameSite=Lax{secure}",
                })
            elif not self._has_access():
                self._send(401, LOCKED_PAGE, "text/html; charset=utf-8")
            else:
                self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/lessons.json":
            self._send(200, LESSONS_FILE.read_bytes())
        elif (m := re.fullmatch(r"/public/([A-Za-z0-9_-]+\.(?:jpe?g|png|webp|gif))", path, re.I)) and (HERE / "public" / m.group(1)).is_file():
            # Files you can swap in yourself, like public/mike-avatar.jpg.
            f = HERE / "public" / m.group(1)
            types = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
            self._send(200, f.read_bytes(), types[f.suffix.lower()])
        elif (m := re.fullmatch(r"/public/voice/([a-z0-9-]+\.m4a)", path)) and (HERE / "public" / "voice" / m.group(1)).is_file():
            # Each sign's spoken clip (made by tools/make_voice.py). Safari asks for byte ranges of audio.
            data = (HERE / "public" / "voice" / m.group(1)).read_bytes()
            rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if rng and (rng.group(1) or rng.group(2)):
                if rng.group(1):
                    start = int(rng.group(1))
                    end = min(int(rng.group(2) or len(data) - 1), len(data) - 1)
                else:  # bytes=-N: the last N bytes
                    start, end = max(len(data) - int(rng.group(2)), 0), len(data) - 1
                if start > end:
                    self._send(416, b"", "audio/mp4", {"Content-Range": f"bytes */{len(data)}"})
                else:
                    self._send(206, data[start:end + 1], "audio/mp4",
                               {"Accept-Ranges": "bytes", "Content-Range": f"bytes {start}-{end}/{len(data)}"})
            else:
                self._send(200, data, "audio/mp4", {"Accept-Ranges": "bytes"})
        elif (m := re.fullmatch(r"/art/gifs/([a-z0-9-]+\.gif)", path)) and (HERE / "art" / "gifs" / m.group(1)).is_file():
            # Fingerspelling GIFs made from the drawings in art/source (see art/README.md).
            self._send(200, (HERE / "art" / "gifs" / m.group(1)).read_bytes(), "image/gif")
        else:
            self._send(404, {"error": "not found"})

    do_HEAD = do_GET

    def do_OPTIONS(self):  # CORS preflight from the GitHub Pages copy
        if allowed_origin() and self.headers.get("Origin") == allowed_origin():
            self._send(204, b"", "text/plain", {
                "Access-Control-Allow-Methods": "POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type",
                "Access-Control-Max-Age": "86400",
            })
        else:
            self._send(403, {"error": "not allowed"})

    def do_POST(self):
        if not self._has_access():
            self._send(401, {"error": "This link is incomplete or has changed. Open the full SignCoach link again."})
        elif self.path == "/api/lesson":
            def go():
                b = self._json_body()
                client = str(b.get("client") or "")
                client = client if re.fullmatch(r"[A-Za-z0-9-]{8,64}", client) else "shared"
                return start_lesson(b.get("lesson", 0), b.get("sign", 0), client=client)
            self._guard(go)
        elif m := re.fullmatch(r"/api/lesson/([^/]+)/end", self.path):
            self._guard(lambda: end_conversation(m.group(1)))
        else:
            self._send(404, {"error": "not found"})

    def log_message(self, fmt, *args):
        # Never write the access key into the logs.
        print("[signcoach]", re.sub(r"key=[^&\s\"]+", "key=***", fmt % args), flush=True)


if __name__ == "__main__":
    # Locally: http://localhost:8001. On Render (which sets RENDER and PORT): every interface, Render's port.
    port = int(env("SIGNCOACH_PORT", "PORT") or 8001)
    host = env("SIGNCOACH_HOST") or ("0.0.0.0" if env("RENDER") else "127.0.0.1")
    print(f"SignCoach running at http://localhost:{port}" + ("  (locked: open it with ?key=...)" if access_key() else ""), flush=True)
    ThreadingHTTPServer((host, port), Handler).serve_forever()
