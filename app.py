"""The website. Run: python app.py      Try it with made-up bikes: python app.py --demo"""
import argparse
import csv
import hmac
import io
import os
import secrets
import socket
import tempfile
import threading
import time
import webbrowser
from datetime import datetime
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import parking

PORT = 8130
DEMO_PORT = 8131
DEMO = False                   # True shows a banner, skips the PIN and never touches data.csv
SESSIONS = set()               # guards who are signed in, until the app restarts
DATA_LOCK = threading.Lock()   # one change at a time, so two bikes cannot clash
PIN_LOCK = threading.Lock()    # one PIN try at a time
FILES = {"/style.css": "text/css", "/gate.js": "text/javascript"}
COLOURS = 5                    # zones after the fifth are all grey


def get_pin():
    """Read the guard PIN. The first run makes a random one."""
    if not os.path.exists(parking.PIN_FILE):
        with open(parking.PIN_FILE, "w", encoding="utf-8") as f:
            f.write(f"{secrets.randbelow(1_000_000):06d}")
    with open(parking.PIN_FILE, encoding="utf-8") as f:
        return f.read().strip()


# ---------- SMALL PIECES ----------

def today():
    return parking.clock().strftime("%Y-%m-%d")


def nice_time(text):
    """13:15 becomes 1:15 PM."""
    return datetime.strptime(text, "%H:%M").strftime("%I:%M %p").lstrip("0") if text else ""


def nice_date(text):
    return datetime.strptime(text, "%Y-%m-%d").strftime("%d/%m/%Y")


def spot_name(spot):
    """F-B09 becomes 'First floor, row B, spot 9'. A rider's 'near' stays as it is."""
    if spot in parking.RIDER_PLACES:
        return spot
    return f"{parking.FLOORS[spot[0]]}, row {spot[2]}, spot {int(spot[3:])}"


def colour(zone):
    return f"c{min(zone, COLOURS)}"


GUARD_LINKS = [("/", "Gate"), ("/sign", "Gate sign"), ("/history", "History"),
               ("/reply", "Rider replies"), ("/settings", "Settings")]
STUDENT_LINKS = [("/student", "Park my bike"), ("/login", "Guard")]


def page(path, body, query, guard):
    links = "".join(f'<a href="{url}"{" class=on aria-current=page" if url == path else ""}>{name}</a>'
                    for url, name in (GUARD_LINKS if guard else STUDENT_LINKS))
    banner = '<p class="demo">Demo with made-up bikes. Never submit this data.</p>' if DEMO else ""
    message = ""
    if query.get("ok"):
        message = f'<div class="msg" role="status">{escape(query["ok"][0])}</div>'
    if query.get("error"):
        message = f'<div class="msg bad" role="alert">{escape(query["error"][0])}</div>'
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>PES bike parking</title><link rel="icon" href="data:,">'
            f'<link rel="stylesheet" href="/style.css"></head><body>{banner}'
            f"<header><b>PES Bike Parking</b><nav>{links}</nav></header>"
            f'<main class="{"wide" if path == "/" else "narrow"}">{message}{body}</main></body></html>')


# ---------- GATE PAGE: THE GUARD'S MAIN SCREEN ----------

def bike_in_form(usual):
    now = parking.clock().strftime("%H:%M")
    departments = "".join(
        f'<label class="tile {colour(parking.zone_number(usual[d], usual))}">'
        f'<input type="radio" name="department" value="{escape(d)}" data-usual="{usual[d]}" required>'
        f"<span><b>{escape(d)}</b><small><i></i>{nice_time(usual[d])}</small></span></label>"
        for d in parking.DEPARTMENTS)
    times = "".join(
        f'<label class="tile"><input type="radio" name="planned_out" value="{t}"><span>{nice_time(t)}</span></label>'
        for t in sorted(set(usual.values())) if t > now)
    return f"""<form method="post" action="/park" id="in-form">
<fieldset><legend>1. Which department?</legend><div class="tiles">{departments}</div></fieldset>
<fieldset><legend>2. When will you leave?</legend><div class="tiles">{times}
<label class="other">Other <input type="time" name="other_time" min="{now}" aria-label="Another leaving time"></label></div></fieldset>
<input type="hidden" name="spot"><p id="chosen" hidden></p>
<button class="go">Give a spot</button></form>"""


def bike_out_form():
    return """<form method="post" action="/out" id="out-form">
<label>Spot <input name="spot" class="plate-in" placeholder="F-B09" autocomplete="off" autocapitalize="characters" required></label>
<p id="leaving" class="soft">Type the spot, or tap the bike on the map.</p>
<div class="two"><label>Bikes moved <input name="bikes_moved" inputmode="numeric" placeholder="0 if none"></label>
<label>Minutes waited <input name="wait_minutes" inputmode="numeric"></label></div>
<button class="go out">Bike out</button></form>"""


def last_action(entries, query):
    """The big yellow answer, with a way to undo it."""
    for kind in ("in", "out"):
        wanted = query.get(kind, [""])[0]
        for e in entries:
            if e["id"] == wanted and e["source"] == "gate" and bool(e["actual_out"]) == (kind == "out"):
                about = f"{escape(e['department'])}, leaves {nice_time(e['planned_out'])}"
                when = f"In: {nice_date(e['date'])} {nice_time(e['time_in'])}"
                if kind == "out":
                    when += f"<br>Out: {nice_date(e['date'])} {nice_time(e['actual_out'])}"
                return f"""<div class="result" role="status"><h2>{"Park at" if kind == "in" else "Bike left"}</h2>
<div class="plate{'' if kind == "in" else " gone"}">{e['spot']}</div>
<p>{spot_name(e['spot'])}<br>{about}<br>{when}</p>
<form method="post" action="/undo"><input type="hidden" name="kind" value="{kind}">
<input type="hidden" name="ticket" value="{e['id']}"><button class="plain">Undo last</button></form></div>""", e
    return '<div class="result"><h2>Park at</h2><div class="plate empty">?</div><p class="soft">The spot shows here.</p></div>', None


def zone_of_spots(usual):
    starts = [start for _, start in parking.zones(usual)]
    return {spot: sum(1 for start in starts if start <= i) - 1 for i, spot in enumerate(parking.SPOTS)}


def map_grid(floor, bar):
    """Rows D, A, B, C and E laid out like the real floor. bar(spot) draws one spot."""
    def row(letter):
        size = parking.SIZES[f"{floor}-{letter}"]
        bars = "".join(bar(f"{floor}-{letter}{n:02d}") for n in range(1, size + 1))
        arrow = "<b>&larr; EXIT</b>" if letter == parking.EXIT_ROW else ""
        return f'<div class="row row-{letter}"><small>Row {letter}</small><div>{bars}</div>{arrow}</div>'

    return f'{row("D")}<div class="rows">{row("A")}{row("B")}{row("C")}</div>{row("E")}'


def floor_map(floor, taken, usual, last):
    zone_of = zone_of_spots(usual)

    def bar(spot):
        e = taken.get(spot)
        if not e:
            return f'<i class="{colour(zone_of[spot])}" data-spot="{spot}"></i>'
        here = " here" if last and last["id"] == e["id"] else ""
        return (f'<i class="{colour(parking.zone_number(e["planned_out"], usual))} full{here}" data-spot="{spot}" '
                f'data-bike="{escape(e["department"])}, leaves {nice_time(e["planned_out"])}, in {nice_time(e["time_in"])}"></i>')

    total = sum(size for name, size in parking.SIZES.items() if name[0] == floor)
    parked = sum(1 for spot in taken if spot[0] == floor)
    return f"""<section><div class="head"><h2>{parking.FLOORS[floor]}</h2><span>{parked} parked, {total - parked} empty</span></div>
<div class="scroll"><div class="map" role="img" aria-label="{parking.FLOORS[floor]}: {parked} of {total} spots taken">
{map_grid(floor, bar)}</div></div></section>"""


# ---------- GATE SIGN: SO NOBODY HAS TO BE ASKED IN THE 8 AM RUSH ----------

def sign_page(query):
    usual = parking.leaving_times(parking.load())
    zone_of = zone_of_spots(usual)
    names = {}
    for department, leaving in usual.items():
        names.setdefault(leaving, []).append(department)
    boxes = "".join(
        f'<li class="{colour(i)}"><b>{escape(", ".join(names[leaving]))}</b><span>leaves {nice_time(leaving)}</span></li>'
        for i, (leaving, _) in enumerate(parking.zones(usual)))
    maps = "".join(
        f'<h2>{name}</h2><div class="scroll"><div class="map" role="img" aria-label="{name}: the area for each colour">'
        f"""{map_grid(floor, lambda spot: f'<i class="{colour(zone_of[spot])}"></i>')}</div></div>"""
        for floor, name in parking.FLOORS.items())
    return f"""<section class="noprint"><div class="head"><h2>Sign for the gate</h2>
<button class="plain" onclick="print()">Print</button></div>
<p class="soft">Everyone comes for 8 AM, so riders can read this instead of being asked one by one.
Before you put it up, check that the exit and the rows are drawn where they really are.</p></section>
<section class="sign"><h1>Park in your department's colour</h1><ul>{boxes}</ul>{maps}
<p>Leaving at a different time today? Use the colour for that time. Not sure? Ask the guard.</p></section>"""


def gate_page(query):
    entries = parking.load()
    taken = parking.taken_spots(entries, today())
    usual = parking.leaving_times(entries)
    result, last = last_action(entries, query)

    alerts = "".join(
        f'<div class="alert"><p><b>Blocked bike at {e["spot"]}</b><br>{spot_name(e["spot"])}. '
        f'{escape(e["department"])}, asked at {nice_time(e["blocked_at"])}</p>'
        f'<form method="post" action="/helped"><input type="hidden" name="ticket" value="{e["id"]}">'
        f"<button>Bike is free now</button></form></div>"
        for e in taken.values() if parking.is_blocked(e))
    inside = {d: sum(1 for e in taken.values() if e["department"] == d) for d in parking.DEPARTMENTS}
    leaving = "".join(
        f'<tr><td class="{colour(parking.zone_number(t, usual))}"><i></i>{escape(d)}</td><td>{nice_time(t)}</td>'
        f"<td>{parking.suggest(t, taken, usual) or 'Full'}</td><td>{inside[d]}</td></tr>"
        for d, t in sorted(usual.items(), key=lambda item: item[1]))
    maps = "".join(floor_map(floor, taken, usual, last) for floor in parking.FLOORS)

    return f"""<div id="alerts" aria-live="assertive">{alerts}</div>
<div class="gate"><div class="side"><section class="desk">
<input type="radio" name="mode" id="mode-in" checked><input type="radio" name="mode" id="mode-out">
<div class="modes"><label for="mode-in">Bike in</label><label for="mode-out">Bike out</label></div>
{bike_in_form(usual)}{bike_out_form()}{result}</section>
<section><h2>Who leaves when</h2><table id="leaving-table"><tr><th>Course</th><th>Ends</th><th>Next spot</th><th>Inside</th></tr>{leaving}</table></section></div>
<div class="side"><div id="map" class="side">{maps}</div>
<p id="readout" class="soft">Solid means a bike is parked. Pale means empty. The colour shows when that zone leaves.</p></div></div>
<script src="/gate.js"></script>"""


# ---------- THE GUARD'S OTHER PAGES ----------

SHOWN = [c for c in parking.COLUMNS if c != "code"]  # ticket codes stay secret


def data_csv():
    out = io.StringIO()
    writer = csv.DictWriter(out, SHOWN, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(parking.load())
    return out.getvalue()


def history_page(query):
    entries, bad = parking.read_file()
    r = parking.report(entries)
    problems = ""
    if bad:
        items = "".join(f"<li>Line {line}: {escape(reason)}</li>" for line, reason, _ in bad)
        problems = (f'<section class="problem"><h2>{len(bad)} bad rows were skipped</h2><ul>{items}</ul>'
                    "<p>They are still in data.csv. Fix them there.</p></section>")
    warning = "" if r["enough"] else (
        f'<div class="msg warn">Only {r["entries"]} of {parking.MIN_ENTRIES} entries so far. '
        "Do not draw conclusions yet.</div>")
    wait = "Not known" if r["average_wait"] is None else f'{r["average_wait"]} min'

    def late(value):
        if value is None:
            return "Not known"
        return f"{abs(value)} min {'late' if value > 0 else 'early'}" if value else "On time"

    departments = "".join(f"<tr><td>{escape(n)}</td><td>{count}</td><td>{late(value)}</td></tr>"
                          for n, count, value in r["departments"])
    lines = "".join(
        f"<tr><td>{nice_date(e['date'])}</td><td>{escape(e['department'])}</td><td><b>{e['spot']}</b></td>"
        f"<td>{nice_time(e['time_in'])}</td><td>{nice_time(e['planned_out'])}</td>"
        f"<td>{nice_time(e['actual_out']) or 'Not yet'}</td><td>{e['bikes_moved']}</td><td>{e['wait_minutes']}</td>"
        f"<td>{'Gate' if e['source'] == 'gate' else 'Rider told us'}</td></tr>"
        for e in reversed(entries)) or '<tr><td colspan="9">No bikes recorded yet.</td></tr>'
    return f"""{warning}{problems}<div class="stats">
<section><b>{r['entries']}</b>entries</section>
<section><b>{r['had_to_move']} of {r['moved_known']}</b>had to move another bike</section>
<section><b>{wait}</b>average wait when blocked</section></div>
<section><div class="head"><h2>All bikes</h2><a class="button" href="/data.csv">Download data.csv</a></div>
<div class="scroll"><table class="list"><tr><th>Date</th><th>Course</th><th>Spot</th><th>Came in</th><th>Planned</th><th>Left</th>
<th>Bikes moved</th><th>Minutes waited</th><th>From</th></tr>{lines}</table></div></section>
<section><h2>Leaving compared with the plan</h2><table><tr><th>Course</th><th>Entries</th><th>Average</th></tr>{departments}</table></section>"""


def reply_page(query):
    departments = "".join(f"<option>{escape(d)}</option>" for d in parking.DEPARTMENTS)
    places = "".join(f"<option value={p}>{p.title()}</option>" for p in parking.RIDER_PLACES)
    return f"""<section><h2>Add what a rider told you</h2>
<p class="soft">Only for a real trip on a known date. No names or number plates. Leave unknown answers blank.</p>
<form method="post" action="/reply"><div class="two">
<label>Date <input type="date" name="date" max="{today()}" required></label>
<label>Department <select name="department" required><option value="">Choose</option>{departments}</select></label>
<label>Where, from the exit <select name="place" required><option value="">Choose</option>{places}</select></label>
<label>Time parked <input type="time" name="time_in" required></label>
<label>Planned leaving time <input type="time" name="planned_out" required></label>
<label>Actual leaving time <input type="time" name="actual_out"></label>
<label>Bikes moved <input name="bikes_moved" inputmode="numeric"></label>
<label>Minutes waited <input name="wait_minutes" inputmode="numeric"></label></div>
<button class="go">Save reply</button></form></section>"""


def settings_page(query):
    departments = "".join(
        f'<input name="name" value="{escape(name)}" aria-label="Department"><input type="time" name="time" value="{t}" aria-label="Class ends">'
        for name, t in [*parking.DEPARTMENTS.items(), ("", ""), ("", "")])
    rows = "".join(
        f"<tr><th>{name}</th>" + "".join(
            f'<td><input name="{floor}-{letter}" value="{parking.SIZES[f"{floor}-{letter}"]}" inputmode="numeric" '
            f'aria-label="{name} row {letter}"></td>' for letter in parking.ROW_SIZES) + "</tr>"
        for floor, name in parking.FLOORS.items())
    exits = "".join(f'<label class="tile"><input type="radio" name="exit_row" value="{x}"{" checked" if x == parking.EXIT_ROW else ""}>'
                    f"<span>Row {x}</span></label>" for x in "ABC")
    return f"""<form method="post" action="/settings">
<section><h2>When each class ends</h2><p class="soft">Clear a name to remove it. Use the empty lines to add one.</p>
<div class="pairs">{departments}</div></section>
<section><h2>How many bikes fit in each row</h2><p class="soft">Use 0 to close a row.</p>
<div class="scroll"><table class="sizes"><tr><th></th>{"".join(f"<th>Row {x}</th>" for x in parking.ROW_SIZES)}</tr>{rows}</table></div>
<fieldset><legend>Which row is level with the exit?</legend><div class="tiles">{exits}</div></fieldset></section>
<button class="go">Save settings</button></form>"""


def login_page(query):
    return """<section class="login"><h2>Guard sign in</h2><form method="post" action="/login">
<label>PIN <input type="password" name="pin" inputmode="numeric" autocomplete="off" autofocus required></label>
<button class="go">Sign in</button></form></section>"""


# ---------- STUDENT PAGES (optional, for students who use their own phone) ----------

def student_page(query):
    free = len(parking.SPOTS) - len(parking.taken_spots(parking.load(), today()))
    buttons = "".join(f'<button name="department" value="{escape(d)}">{escape(d)}</button>' for d in parking.DEPARTMENTS)
    return f"""<section><h2>Where should I park?</h2><form method="post" action="/checkin">
<label>Leaving time today <input type="time" name="planned_out"></label>
<p class="soft">Leave it blank to use the time your class ends.</p>
<p><b>Tap your department</b></p><div class="tiles">{buttons}</div></form>
<p class="soft">{free} of {len(parking.SPOTS)} spots free, counting only bikes that checked in. No name or number plate is needed.</p></section>"""


def ticket_page(e):
    code = f'<input type="hidden" name="code" value="{escape(e["code"])}">'
    if parking.is_blocked(e):
        help_box = (f'<section class="problem"><h2>Suraj has been told</h2>'
                    f"<p>You asked for help at {nice_time(e['blocked_at'])}. Please wait near your bike.</p></section>")
    else:
        help_box = (f'<section><h2>Is your bike blocked?</h2><form method="post" action="/help">{code}'
                    f'<button class="go out">Call Suraj to my bike</button></form></section>')
    return f"""<section><h2>Park at</h2><div class="plate">{e['spot']}</div>
<p>{spot_name(e['spot'])}<br>Leaving at {nice_time(e['planned_out'])}</p>
<p class="soft">Keep this page open, or open the site again on this phone.</p></section>{help_box}
<section><h2>Leaving now?</h2><form method="post" action="/checkout">{code}
<label>How many bikes had to be moved? <input name="bikes_moved" inputmode="numeric" placeholder="0 if none"></label>
<button class="go">I have left</button></form></section>"""


GUARD_PAGES = {"/": gate_page, "/sign": sign_page, "/history": history_page, "/reply": reply_page, "/settings": settings_page}


# ---------- WHAT EACH BUTTON DOES ----------
# Each one returns (page to show next, message).

def ticket_from(get):
    e = parking.find_by_code(get("code"))
    if not e:
        raise ValueError("This ticket is no longer active")
    return e["id"]


def do_help(get):
    e = parking.ask_help(ticket_from(get))
    return f"/ticket?code={e['code']}", ""


def do_checkout(get):
    parking.leave(ticket_from(get), get("bikes_moved"))
    return "/student", "Thank you. Ride safely!"


def do_park(get):
    e = parking.park(get("department"), get("other_time") or get("planned_out"), get("spot"))
    return f"/?in={e['id']}", ""


def do_out(get):
    e = parking.leave(parking.ticket_at(get("spot")), get("bikes_moved"), get("wait_minutes"))
    return f"/?out={e['id']}", ""


def do_undo(get):
    if get("kind") == "out":
        e = parking.undo_leave(get("ticket"))
        return "/", f"{e['spot']} is parked again"
    e = parking.cancel(get("ticket"))
    return "/", f"{e['spot']} is empty again"


def do_helped(get):
    e = parking.help_done(get("ticket"))
    return "/", f"{e['spot']} is free. Waited {e['wait_minutes'] or 0} minutes"


def do_reply(get):
    e = parking.add_reply(*[get(n) for n in (
        "date", "department", "place", "time_in", "planned_out",
        "actual_out", "bikes_moved", "wait_minutes")])
    return "/reply", f"Saved as entry {e['id']}"


def do_settings(get):
    parking.save_settings(zip(get.all("name"), get.all("time")),
                          {row: get(row) for row in parking.SIZES}, get("exit_row"))
    return "/settings", "Settings saved"


STUDENT_ACTIONS = {"/help": do_help, "/checkout": do_checkout}
GUARD_ACTIONS = {"/park": do_park, "/out": do_out, "/undo": do_undo,
                 "/helped": do_helped, "/reply": do_reply, "/settings": do_settings}


class Form:
    """What was typed in a form. get("x") is one value, get.all("x") is every value."""

    def __init__(self, text):
        self.values = parse_qs(text, keep_blank_values=True)

    def __call__(self, name):
        return self.all(name)[0] if self.all(name) else ""

    def all(self, name):
        return self.values.get(name, [])


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass  # ticket codes are in the addresses, so do not print them

    def cookie(self, name):
        found = SimpleCookie(self.headers.get("Cookie", "")).get(name)
        return found.value if found else ""

    def is_guard(self):
        return DEMO or self.cookie("guard") in SESSIONS

    def send_text(self, text, kind="text/html"):
        body = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def go(self, url, ok="", error="", cookie=""):
        if ok or error:
            url += ("&" if "?" in url else "?") + (f"ok={quote(ok)}" if ok else f"error={quote(error)}")
        self.send_response(303)
        self.send_header("Location", url)
        if cookie:
            self.send_header("Set-Cookie", f"{cookie}; Path=/; HttpOnly; SameSite=Strict")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        path, query, guard = url.path, parse_qs(url.query), self.is_guard()
        if path in FILES:
            with open(os.path.join(parking.HERE, "web", path[1:]), encoding="utf-8") as f:
                return self.send_text(f.read(), FILES[path])
        with DATA_LOCK:
            if path == "/student":
                mine = parking.find_by_code(self.cookie("ticket"))
                if mine:
                    return self.go(f"/ticket?code={mine['code']}")
                body = student_page(query)
            elif path == "/ticket":
                mine = parking.find_by_code(query.get("code", [""])[0])
                if not mine:
                    return self.go("/student", error="This ticket is no longer active")
                body = ticket_page(mine)
            elif path == "/login":
                body = login_page(query)
            elif path in GUARD_PAGES or path == "/data.csv":
                if not guard:
                    return self.go("/login")
                if path == "/data.csv":
                    return self.send_text(data_csv(), "text/csv")
                body = GUARD_PAGES[path](query)
            else:
                return self.send_error(404)
        self.send_text(page(path, body, query, guard and path in GUARD_PAGES))

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
        except ValueError:
            size = -1
        if not 0 <= size <= 20_000:
            return self.send_error(400)
        get = Form(self.rfile.read(size).decode("utf-8", "replace"))
        path = self.path

        if path == "/login":
            with PIN_LOCK:
                right = hmac.compare_digest(get("pin").encode(), get_pin().encode())
                if not right:
                    time.sleep(1)  # makes guessing slow
            if not right:
                return self.go("/login", error="Wrong PIN")
            session = secrets.token_urlsafe(24)
            SESSIONS.add(session)
            return self.go("/", cookie=f"guard={session}")

        if path == "/checkin":
            with DATA_LOCK:
                try:
                    # Tapping twice must not take two spots.
                    e = (parking.find_by_code(self.cookie("ticket"))
                         or parking.park(get("department"), get("planned_out")))
                except ValueError as problem:
                    return self.go("/student", error=str(problem))
            return self.go(f"/ticket?code={e['code']}", cookie=f"ticket={e['code']}")

        if path in GUARD_ACTIONS and not self.is_guard():
            return self.go("/login", error="Please sign in")
        action = STUDENT_ACTIONS.get(path) or GUARD_ACTIONS.get(path)
        if not action:
            return self.send_error(404)
        try:
            with DATA_LOCK:
                url, message = action(get)
            self.go(url, ok=message)
        except ValueError as problem:
            back = "/student" if path in STUDENT_ACTIONS else path if path in GUARD_PAGES else "/"
            self.go(back, error=str(problem))


class Server(ThreadingHTTPServer):
    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows would let two copies share a port
            self.allow_reuse_address = False
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def wifi_address():
    """This computer's address on the Wi-Fi. No data is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "YOUR-COMPUTER-ADDRESS"


def main():
    global DEMO
    parser = argparse.ArgumentParser(description="PES bike parking website")
    parser.add_argument("--share", action="store_true", help="let phones on the same Wi-Fi open it")
    parser.add_argument("--open", action="store_true", help="open it in the browser")
    parser.add_argument("--demo", action="store_true", help="made-up bikes in a temporary folder")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    port = args.port or (DEMO_PORT if args.demo else PORT)
    if args.demo:
        import demo
        DEMO = True
        demo.fill(tempfile.mkdtemp(prefix="bike-parking-demo-"))
    try:
        server = Server(("0.0.0.0" if args.share else "127.0.0.1", port), Handler)
    except OSError:
        raise SystemExit(f"Port {port} is busy or blocked. If the tool is already open, use that one. "
                         f"If not, try: python app.py --port 8200")
    address = wifi_address() if args.share else "localhost"
    if DEMO:
        print(f"DEMO with made-up bikes: http://{address}:{port}")
    else:
        print(f"Suraj:    http://{address}:{port}   PIN: {get_pin()}")
        print(f"Students: http://{address}:{port}/student   (optional)")
    print("Press Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(f"http://localhost:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
