"""The public demo on Vercel: the same website as app.py --demo, but every visitor gets their own day.

A hosted copy cannot keep files, and strangers should not see each other's changes. So the made-up
bikes are the same for everyone, and what one visitor changed is kept in a cookie in their browser.
"""
import base64
import csv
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

app.use_demo()
ONE_VISITOR = threading.Lock()  # parking.py keeps its data in one place, so one visitor at a time
COOKIE_LIMIT = 3900             # browsers drop a cookie above 4096 bytes
DAY_LASTS = 6 * 60 * 60         # after this a visitor gets a new day
START = list(parking.settings())
DATE = parking.COLUMNS.index("date")


def rows_in_file(today):
    """{id: row} from data.csv. Today's date is left blank, because every visitor starts on their own day."""
    with open(parking.DATA_FILE, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))[1:]
    return {row[0]: ["" if i == DATE and value == today else value for i, value in enumerate(row)] for row in rows}


demo.fill(tempfile.mkdtemp(prefix="bike-parking-live-"))
BIKES = rows_in_file(app.today())

OLD_BANNER = "Demo with made-up bikes. Never submit this data."
BANNER = ('Live demo with made-up bikes. Only you see what you change here. <a href="/restart">Start again</a><br>'
          'A student project, not an official PES University site. '
          '<a href="https://github.com/devtejasx/pes-bike-parking">Code on GitHub</a> &middot; '
          '<a href="/findings">What 20 real riders told me</a>')
ABOUT = "Gives every bike a parking spot by when its rider leaves, so early leavers do not get blocked. Live demo."
make_page = app.page


def page(*args):
    return (make_page(*args).replace(OLD_BANNER, BANNER)
            .replace("<body>", '<body data-refresh="off">')
            .replace("</title>", f'</title><meta name="description" content="{ABOUT}">'
                                 f'<meta property="og:title" content="PES bike parking">'
                                 f'<meta property="og:description" content="{ABOUT}">'))


app.page = page


def pack(started):
    """The cookie: when the day started, the settings, and only what differs from the made-up bikes.

    A made-up bike that changed is kept as {id: {column number: new value}}, a new bike as its whole row.
    """
    now = rows_in_file(started.strftime("%Y-%m-%d"))
    changed = {id: {i: new for i, (new, old) in enumerate(zip(now[id], row)) if new != old}
               for id, row in BIKES.items() if id in now}
    settings = list(parking.settings())
    day = {"start": int(started.timestamp()), "settings": None if settings == START else settings,
           "gone": [id for id in BIKES if id not in now], "changed": {id: diff for id, diff in changed.items() if diff},
           "new": [row for id, row in now.items() if id not in BIKES]}
    text = json.dumps(day, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(zlib.compress(text, 9)).decode()


def unpack(text):
    """The opposite of pack. Anything odd gives a new day. The limits stop a made-up cookie from doing harm."""
    try:
        day = json.loads(zlib.decompressobj().decompress(base64.urlsafe_b64decode(text), 200_000))
        started = datetime.fromtimestamp(int(day["start"]))
        if not timedelta(0) <= datetime.now() - started < timedelta(seconds=DAY_LASTS):
            raise ValueError("an old day")
        rows = {id: list(row) for id, row in BIKES.items() if id not in day["gone"]}
        for id, diff in day["changed"].items():
            for column, value in diff.items():
                rows[id][int(column)] = str(value)
        rows.update({str(row[0]): [str(value) for value in row] for row in day["new"]})
        if day["settings"]:
            *checked, removed = day["settings"]
            checked[0] = checked[0].items()
            parking.use_settings(*parking.check_settings(*checked), [str(name) for name in removed])
        return started, rows
    except Exception:  # noqa: BLE001  a broken cookie must never break the page
        parking.use_settings(*START)
        return datetime.now(), BIKES


def open_day(text):
    """Set the parking up exactly as this visitor left it."""
    app.DONE.clear()  # one visitor's day is in their cookie, so nothing is remembered here
    parking.use_settings(*START)
    parking.clock = datetime.now
    started, rows = unpack(text)
    today = started.strftime("%Y-%m-%d")
    with open(parking.DATA_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(parking.COLUMNS)
        for id in sorted(rows, key=lambda id: int(id) if id.isdecimal() else 0):
            writer.writerow([value or today if i == DATE else value for i, value in enumerate(rows[id])])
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
