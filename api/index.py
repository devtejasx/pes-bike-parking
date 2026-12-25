"""The public demo on Vercel: the same website as app.py --demo, but every visitor gets their own day.

A hosted copy cannot keep files, and strangers should not see each other's changes. So the made-up
bikes are the same for everyone, and what one visitor changed is kept in a cookie in their browser.
"""
import base64
import json
import os
import sys
import tempfile
import threading
import time
import zlib
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
if hasattr(time, "tzset"):  # the host runs on UTC, the parking is in India
    os.environ["TZ"] = "IST-5:30"
    time.tzset()

import app  # noqa: E402
import demo  # noqa: E402
import parking  # noqa: E402

app.DEMO = True
ONE_VISITOR = threading.Lock()  # parking.py keeps its data in one place, so one visitor at a time
COOKIE_LIMIT = 3900             # browsers drop a cookie above 4096 bytes
DAY_LASTS = 6 * 60 * 60         # after this a visitor gets a new day
START = parking.DEPARTMENTS, parking.SIZES, parking.EXIT_ROW

demo.fill(tempfile.mkdtemp(prefix="bike-parking-live-"))
with open(parking.DATA_FILE, encoding="utf-8") as f:
    HEADER, *BIKES = f.read().splitlines()
MADE_ON = BIKES[0].split(",")[1]

OLD_BANNER = "Demo with made-up bikes. Never submit this data."
BANNER = ('Live demo with made-up bikes. Only you see what you change here. <a href="/restart">Start again</a><br>'
          'A student project, not an official PES University site. '
          '<a href="https://github.com/devtejasx/pes-bike-parking">Code on GitHub</a>')
ABOUT = "Gives every bike a parking spot by when its rider leaves, so early leavers do not get blocked. Live demo."
make_page = app.page


def page(*args):
    return (make_page(*args).replace(OLD_BANNER, BANNER)
            .replace("<body>", '<body data-refresh="off">')
            .replace("</title>", f'</title><meta name="description" content="{ABOUT}">'
                                 f'<meta property="og:title" content="PES bike parking">'
                                 f'<meta property="og:description" content="{ABOUT}">'))


app.page = page


def bikes_on(started):
    """The made-up bikes, dated the day this visitor started."""
    return [line.replace(MADE_ON, started.strftime("%Y-%m-%d"), 1) for line in BIKES]


def pack(started):
    """The cookie: when the day started, the settings, and only the lines that differ from the made-up bikes."""
    with open(parking.DATA_FILE, encoding="utf-8") as f:
        lines = f.read().splitlines()[1:]
    first = bikes_on(started)
    now, before = set(lines), set(first)
    settings = parking.DEPARTMENTS, parking.SIZES, parking.EXIT_ROW
    day = {"start": int(started.timestamp()), "settings": None if settings == START else settings,
           "gone": [i for i, line in enumerate(first) if line not in now],
           "new": [line for line in lines if line not in before]}
    text = json.dumps(day, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(zlib.compress(text, 9)).decode()


def unpack(text):
    """The opposite of pack. Anything odd gives a new day. The limits stop a made-up cookie from doing harm."""
    try:
        day = json.loads(zlib.decompressobj().decompress(base64.urlsafe_b64decode(text), 100_000))
        started = datetime.fromtimestamp(int(day["start"]))
        if not timedelta(0) <= datetime.now() - started < timedelta(seconds=DAY_LASTS):
            raise ValueError("an old day")
        gone, new = {int(i) for i in day["gone"]}, [str(line) for line in day["new"]]
        if day["settings"]:
            departments, sizes, exit_row = day["settings"]
            parking.save_settings(departments.items(), sizes, exit_row)  # checks every value
        return started, gone, new
    except Exception:  # noqa: BLE001  a broken cookie must never break the page
        parking.use_settings(*START)
        return datetime.now(), set(), []


def line_number(line):
    first = line.split(",", 1)[0]
    return int(first) if first.isdecimal() else 0


def open_day(text):
    """Set the parking up exactly as this visitor left it."""
    for file in (parking.DATA_FILE, parking.SETTINGS_FILE):
        if os.path.exists(file):
            os.remove(file)
    parking.use_settings(*START)
    parking.clock = datetime.now
    started, gone, new = unpack(text)
    lines = [line for i, line in enumerate(bikes_on(started)) if i not in gone] + new
    with open(parking.DATA_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join([HEADER, *sorted(lines, key=line_number)]) + "\n")
    opening = started.replace(hour=9, minute=30, second=0, microsecond=0)
    parking.clock = lambda: opening + (datetime.now() - started)  # like demo.py, the day starts at 9:30 AM
    return started


class handler(app.Handler):  # Vercel looks for this name
    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path == "/restart":
            return super().go("/", cookie="day=; Max-Age=0; Secure")
        if path == "/login":
            return super().go("/")
        # Messages come from our own buttons. A link on another site must not put words on this page.
        if self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
            self.path = path + "?" + "&".join(p for p in query.split("&") if not p.startswith(("ok=", "error=")))
        with ONE_VISITOR:
            open_day(self.cookie("day"))
            super().do_GET()

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        if self.path == "/login":
            return self.send_error(404)
        with ONE_VISITOR:
            self.started = open_day(self.cookie("day"))
            super().do_POST()

    def go(self, url, ok="", error="", cookie=""):
        if not error and self.command == "POST":
            day = pack(self.started)
            if len(day) > COOKIE_LIMIT:
                raise ValueError("This demo day is full. Press Start again at the top.")
            cookie = f"day={day}; Max-Age={DAY_LASTS}; Secure"
        super().go(url, ok, error, cookie)
