#!/usr/bin/env python3
"""Keep the public SignCoach link (https://mikefinest.github.io/signcoach/) working
while this Mac is on.

It runs server.py on port 8002 and a free Cloudflare quick tunnel to it. Cloudflare
drops quick tunnels now and then (a network hiccup is enough), and a new tunnel gets
a new address. So this checks the tunnel every 30 seconds; when it stops answering,
it opens a new one, writes the new address into backend.json and pushes that one
file to GitHub, and the page follows it within a minute or two.

    python3 keep_online.py

Needs `cloudflared` and `gh` (logged in) in .bin/ or on the PATH. Lessons are capped
at 3 at a time and 30 a day (override with SIGNCOACH_MAX_LIVE / SIGNCOACH_MAX_PER_DAY).
"""

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
PORT = 8002
CHECK_EVERY = 30          # seconds between checks
FAILS_BEFORE_NEW_TUNNEL = 4
LOGS = HERE / ".logs"
TUNNEL_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
AUTHOR = ["-c", "user.name=mikefinest",
          "-c", "user.email=336514174+mikefinest@users.noreply.github.com"]


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def find_tool(name):
    path = os.environ.get(name.upper()) or HERE / ".bin" / name
    if Path(path).is_file():
        return str(path)
    found = shutil.which(name)
    if not found:
        sys.exit(f"Can't find {name}: put it in {HERE / '.bin'} or on the PATH.")
    return found


CLOUDFLARED = find_tool("cloudflared")
GH = find_tool("gh")


def http_status(url, resolve=None):
    cmd = ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", "10", url]
    if resolve:
        cmd[1:1] = ["--resolve", resolve]
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20).stdout.strip()
    except subprocess.TimeoutExpired:
        return "000"


def local_ok():
    return http_status(f"http://127.0.0.1:{PORT}/healthz") == "200"


def public_ok(url):
    """Check the tunnel from outside, asking 1.1.1.1 for its address so a stale
    local DNS answer for a brand-new name doesn't count as a failure."""
    host = urlparse(url).hostname
    try:
        out = subprocess.run(["dig", "+short", "@1.1.1.1", host, "A"],
                             capture_output=True, text=True, timeout=10).stdout
    except subprocess.TimeoutExpired:
        return False
    ips = [line for line in out.split() if re.fullmatch(r"[\d.]+", line)]
    return bool(ips) and http_status(f"{url}/healthz", f"{host}:443:{ips[0]}") == "200"


class Server:
    def __init__(self):
        self.proc = None
        env = dict(os.environ)
        env["SIGNCOACH_PORT"] = str(PORT)
        env.setdefault("SIGNCOACH_ALLOW_ORIGIN", "https://mikefinest.github.io")
        env.setdefault("SIGNCOACH_MAX_LIVE", "3")
        env.setdefault("SIGNCOACH_MAX_PER_DAY", "30")
        # Locks the bare tunnel address; the team uses the GitHub page, which is let in by its origin.
        env.setdefault("SIGNCOACH_ACCESS_KEY", secrets.token_urlsafe(18))
        self.env = env

    def ensure(self):
        if local_ok():
            return
        self.stop()
        log(f"Starting server.py on port {PORT}")
        out = open(LOGS / "server.log", "a")
        self.proc = subprocess.Popen([sys.executable, "-u", "server.py"], cwd=HERE,
                                     env=self.env, stdout=out, stderr=subprocess.STDOUT)
        for _ in range(20):
            time.sleep(0.5)
            if local_ok():
                return
        log("server.py didn't answer yet; see .logs/server.log")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


class Tunnel:
    def __init__(self):
        self.proc = None
        self.url = None

    def start(self):
        self.stop()
        self.url = None
        self.proc = subprocess.Popen(
            [CLOUDFLARED, "tunnel", "--no-autoupdate", "--url", f"http://localhost:{PORT}"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        for _ in range(60):
            if self.url or self.proc.poll() is not None:
                break
            time.sleep(1)
        return self.url

    def _read(self, proc):
        with open(LOGS / "tunnel.log", "a") as out:
            for line in proc.stdout:
                out.write(line)
                out.flush()
                if not self.url:
                    m = TUNNEL_URL.search(line)
                    if m and "api.trycloudflare.com" not in m.group(0):
                        self.url = m.group(0)

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


def git(*args):
    return subprocess.run(["git", *args], cwd=HERE, capture_output=True, text=True)


def publish(url):
    """Point the GitHub page at url: rewrite backend.json, commit only that file, push."""
    path = HERE / "backend.json"
    data = json.loads(path.read_text())
    if data.get("api") != url:
        data["api"] = url
        path.write_text(json.dumps(data, indent=2) + "\n")
        msg = ("Point the page at Mike's new server address\n\n"
               "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
        git(*AUTHOR, "commit", "-q", "-m", msg, "--", "backend.json")
    for attempt in range(5):
        r = git("-c", "credential.helper=", "-c", f"credential.helper=!'{GH}' auth git-credential",
                "push", "-q", "origin", "main")
        if r.returncode == 0:
            log(f"Page now points at {url}")
            return True
        log(f"Push failed ({r.stderr.strip()[:200]}); retrying")
        time.sleep(15 * (attempt + 1))
    return False


def main():
    LOGS.mkdir(exist_ok=True)
    server, tunnel = Server(), Tunnel()

    def bye(*_):
        tunnel.stop()
        server.stop()
        sys.exit(0)

    signal.signal(signal.SIGTERM, bye)
    signal.signal(signal.SIGINT, bye)

    wait = 30
    while True:
        server.ensure()
        url = tunnel.start()
        if not url:
            log(f"Couldn't open a tunnel (no internet?); trying again in {wait}s")
            time.sleep(wait)
            wait = min(wait * 2, 300)
            continue
        log(f"Tunnel opened: {url}")
        for _ in range(24):           # a new name can take a minute to reach DNS
            if public_ok(url):
                break
            time.sleep(5)
        else:
            log("The new tunnel never answered; opening another")
            continue
        wait = 30
        published = url if publish(url) else None
        if not published:
            log("Couldn't push backend.json; will try again on the next check")

        fails = 0
        while True:
            time.sleep(CHECK_EVERY)
            server.ensure()
            if not tunnel.alive():
                log("cloudflared exited")
                break
            if public_ok(url):
                fails = 0
                if published != url and publish(url):
                    published = url
                continue
            fails += 1
            log(f"Tunnel didn't answer ({fails}/{FAILS_BEFORE_NEW_TUNNEL})")
            if fails >= FAILS_BEFORE_NEW_TUNNEL:
                break
        log("Opening a new tunnel")


if __name__ == "__main__":
    main()
