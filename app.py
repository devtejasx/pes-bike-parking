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
DONE = {}                      # forms already handled, so a double tap cannot save a bike twice
DATA_LOCK = threading.Lock()   # one change at a time, so two bikes cannot clash
PIN_LOCK = threading.Lock()    # one PIN try at a time
FILES = {"/style.css": "text/css", "/gate.js": "text/javascript", "/taps.js": "text/javascript"}
COLOURS = 5                    # leaving times after the fifth are all grey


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
    if text == parking.UNKNOWN:
        return "Not known"
    return datetime.strptime(text, "%H:%M").strftime("%I:%M %p").lstrip("0") if text else ""


def nice_date(text):
    return datetime.strptime(text, "%Y-%m-%d").strftime("%d/%m/%Y")


def spot_name(spot):
    """F-B09 becomes 'First floor, row B, line 2, place 4 from the front'."""
    line, place = divmod(int(spot[3:]) - 1, parking.DEPTH)
    where = f"{parking.FLOORS[spot[0]]}, row {spot[2]}"
    return f"{where}, spot {line + 1}" if parking.DEPTH == 1 else f"{where}, line {line + 1}, place {place + 1} from the front"


def bikes(number):
    return f"{number} bike" if number == 1 else f"{number} bikes"


def colour(group):
    return f"c{min(group, COLOURS)}"


def once():
    """A number for one form. A second tap sends the same number and is not saved again."""
    return f'<input type="hidden" name="once" value="{secrets.token_hex(8)}">'


GUARD_LINKS = [("/", "Gate"), ("/sign", "Gate sign"), ("/history", "History"),
               ("/reply", "Rider replies"), ("/settings", "Settings")]


def page(path, body, query, guard):
    links = "".join(f'<a href="{url}"{" class=on aria-current=page" if url == path else ""}>{name}</a>'
                    for url, name in (GUARD_LINKS if guard else []))
    banner = '<p class="demo">Demo with made-up bikes. Never submit this data.</p>' if DEMO else ""
    message = ""
    if query.get("ok"):
        message = f'<div class="msg" role="status">{escape(query["ok"][0])}</div>'
    if query.get("error"):
        message = f'<div class="msg bad" role="alert">{escape(query["error"][0])}</div>'
    if guard and parking.SETTINGS_PROBLEM:
        message += f'<div class="msg bad" role="alert">{escape(parking.SETTINGS_PROBLEM)}</div>'
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>PES bike parking</title><link rel="icon" href="data:,">'
            f'<link rel="stylesheet" href="/style.css"></head><body>{banner}'
            f"<header><b>PES Bike Parking</b><nav>{links}</nav></header>"
            f'<main class="{"wide" if path == "/" else "narrow"}">{message}{body}</main>'
            f'<script src="/taps.js"></script></body></html>')


# ---------- GATE PAGE: THE GUARD'S MAIN SCREEN ----------

def bike_in_form(usual):
    now = parking.clock().strftime("%H:%M")
    departments = "".join(
        f'<label class="tile {colour(parking.group_number(usual[d], usual))}">'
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
<input type="hidden" name="spot">{once()}<p id="chosen" hidden></p>
<button class="go">Give a spot</button></form>"""


def bike_out_form():
    return f"""<form method="post" action="/out" id="out-form">{once()}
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
                return f"""<div class="result new" role="status"><h2>{"Park at" if kind == "in" else "Bike left"}</h2>
<div class="plate{'' if kind == "in" else " gone"}">{e['spot']}</div>
<p>{spot_name(e['spot'])}<br>{about}<br>{when}</p>
<form method="post" action="/undo"><input type="hidden" name="kind" value="{kind}">
<input type="hidden" name="ticket" value="{e['id']}"><button class="plain">Undo last</button></form></div>""", e
    return '<div class="result"><h2>Park at</h2><div class="plate empty">?</div><p class="soft">The spot shows here.</p></div>', None


def row_of_lines(floor, letter, cell):
    """One row. Every column is a line of bikes with the front at the top."""
    size = parking.SIZES[f"{floor}-{letter}"]
    cells = "".join(cell(f"{floor}-{letter}{n:02d}") for n in range(1, size + 1))
    exit_here = "<b>&larr; EXIT</b>" if letter == parking.EXIT_ROW else ""
    return f'<div class="row row-{letter}"><small>Row {letter} {exit_here}</small><div class="lines">{cells}</div></div>'


def floor_map(floor, taken, usual, last):
    def cell(spot):
        e = taken.get(spot)
        if not e:
            return f'<i data-spot="{spot}"></i>'
        here = " here" if last and last["id"] == e["id"] else ""
        return (f'<i class="{colour(parking.group_number(e["planned_out"], usual))} full{here}" data-spot="{spot}" '
                f'data-bike="{escape(e["department"])}, leaves {nice_time(e["planned_out"])}, in {nice_time(e["time_in"])}"></i>')

    total = sum(size for name, size in parking.SIZES.items() if name[0] == floor)
    parked = sum(1 for spot in taken if spot[0] == floor)
    rows = {letter: row_of_lines(floor, letter, cell) for letter in parking.ROW_SIZES}
    return f"""<section class="floor-{floor}"><div class="head"><h2>{parking.FLOORS[floor]}</h2><span>{parked} parked, {total - parked} empty</span></div>
<div class="scroll"><div class="map" role="img" aria-label="{parking.FLOORS[floor]}: {parked} of {total} spots taken">
{rows["D"]}<div class="rows">{rows["A"]}{rows["B"]}{rows["C"]}</div>{rows["E"]}</div></div></section>"""


def phone_choice(spot):
    """On a phone there is room for one row, so these buttons choose which one. spot is shown first."""
    def choices(name, options, chosen):
        inputs = "".join(f'<input class="see" type="radio" name="{name}" id="see-{key}"{" checked" if key == chosen else ""}>'
                         for key in options)
        labels = "".join(f'<label for="see-{key}">{text}</label>' for key, text in options.items())
        return inputs, f'<div class="modes sees">{labels}</div>'

    floors, floor_labels = choices("see-floor", parking.FLOORS, spot[0])
    rows, row_labels = choices("see-row", {letter: f"Row {letter}" for letter in parking.ROW_SIZES}, spot[2])
    return floors + rows + floor_labels + row_labels


# ---------- GATE SIGN: SO NOBODY HAS TO BE ASKED IN THE 8 AM RUSH ----------

def sign_page(query):
    split, front, back, places = parking.sign(parking.load())
    head = """<section class="noprint"><div class="head"><h2>Sign for the gate</h2>
<button class="plain" onclick="print()">Print</button></div>
<p class="soft">Everyone comes for 8 AM, so riders can read this instead of being asked one by one. Before you put it up,
check on the Settings page how many bikes stand in one line.</p></section>"""
    if parking.DEPTH == 1:
        return head + """<section class="sign"><h1>Park only in a marked spot</h1>
<p>Keep the lane free, so that every bike can leave on its own. Not sure? Ask the guard.</p></section>"""
    time = nice_time(split)
    boxes = f"""<li class="back"><h2>Leaving at {time} or later?</h2><b>{escape(", ".join(back))}</b>
<span>Park at the BACK of a line.</span></li>"""
    if front:
        boxes += f"""<li class="front"><h2>Leaving before {time}?</h2><b>{escape(", ".join(front))}</b>
<span>Park in FRONT, where the back is already full.</span></li>"""
    line = "".join(f'<i class="{"back" if n >= parking.DEPTH - places else "front"}"></i>' for n in range(parking.DEPTH))
    return f"""{head}<section class="sign"><h1>Park by when you leave</h1><ul>{boxes}</ul>
<div class="picture" role="img" aria-label="Lines of {parking.DEPTH} bikes. The last {places} places are for late leavers.">
<small>FRONT, the way out</small><div class="lines" style="--deep:{parking.DEPTH}">{line * 12}</div><small>BACK</small></div>
<p><b>Never more than {parking.DEPTH} bikes in one line.</b> Leaving at a different time today? Follow the time, not the
department. Not sure? Ask the guard.</p></section>"""


def end_of_day(entries):
    """The last job of the day. It has to be opened first, so it cannot be pressed by mistake."""
    still_in = sum(1 for e in entries if e["source"] == "gate" and not e["actual_out"])
    ended = sum(1 for e in entries if e["date"] == today() and e["actual_out"] == parking.UNKNOWN)
    undo = f"""<form method="post" action="/undo-end-day"><button class="plain">Undo end of day ({bikes(ended)})</button></form>""" if ended else ""
    if not still_in:
        return f'<section><h2>End of day</h2><p class="soft">No bikes are waiting to be marked out.</p>{undo}</section>'
    return f"""<section><details{" open" if ended else ""}><summary>End of day</summary>
<p>Not marked out yet: {bikes(still_in)}. Press this when the parking is empty. Their leaving time is saved as
not known, because nobody wrote it down.</p>
<form method="post" action="/end-day"><button class="go out">Mark {bikes(still_in)} as gone</button></form>{undo}</details></section>"""


def gate_page(query):
    entries = parking.load()
    taken = parking.taken_spots(entries, today())
    usual = parking.leaving_times(entries)
    result, last = last_action(entries, query)

    inside = {d: sum(1 for e in taken.values() if e["department"] == d) for d in parking.DEPARTMENTS}
    leaving = "".join(
        f'<tr><td class="{colour(parking.group_number(t, usual))}"><i></i>{escape(d)}</td><td>{nice_time(t)}</td>'
        f"<td>{parking.suggest(t, taken) or 'Full'}</td><td>{inside[d]}</td></tr>"
        for d, t in sorted(usual.items(), key=lambda item: item[1]))
    maps = "".join(floor_map(floor, taken, usual, last) for floor in parking.FLOORS)

    return f"""<div class="gate"><div class="side"><section class="desk">
<input type="radio" name="mode" id="mode-in" checked><input type="radio" name="mode" id="mode-out">
<div class="modes"><label for="mode-in">Bike in</label><label for="mode-out">Bike out</label></div>
{bike_in_form(usual)}{bike_out_form()}{result}</section>
<section><h2>Who leaves when</h2><table id="leaving-table"><tr><th>Course</th><th>Ends</th><th>Next spot</th><th>Inside</th></tr>{leaving}</table></section>{end_of_day(entries)}</div>
<div class="side">{phone_choice(last["spot"] if last else parking.SPOTS[0])}<div id="map" class="side" style="--deep:{parking.DEPTH}">{maps}</div>
<p id="readout" class="soft">Every column is a line of {parking.DEPTH} bikes, front at the top. A colour is a parked bike and shows when it leaves. Grey is empty.</p></div></div>
<script src="/gate.js"></script>"""


# ---------- THE GUARD'S OTHER PAGES ----------

def data_csv():
    out = io.StringIO()
    writer = csv.DictWriter(out, parking.COLUMNS)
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
    groups = "".join(f"<tr><td>{name.replace(parking.EARLY, nice_time(parking.EARLY))}</td><td>{count}</td><td>{moved}</td></tr>"
                     for name, count, moved in r["groups"] if count)
    doubt = ('<p class="soft">Parking near the exit did not help, so the tool looks at who stands in front of whom instead.</p>'
             if r["near_did_not_help"] else "")
    findings = (f"<section><h2>Bikes moved, on average</h2><table><tr><th>Group</th><th>Entries</th><th>Bikes moved</th></tr>"
                f"{groups}</table>{doubt}</section>") if groups else ""
    def left(e):
        return nice_time(e["actual_out"]) or ("Not yet" if e["date"] == today() else "Not marked out")

    lines = "".join(
        f"<tr><td>{nice_date(e['date'])}</td><td>{escape(e['department'])}</td><td><b>{e['spot']}</b></td>"
        f"<td>{nice_time(e['time_in'])}</td><td>{nice_time(e['planned_out'])}</td>"
        f"<td>{left(e)}</td><td>{e['bikes_moved']}</td><td>{e['wait_minutes']}</td>"
        f"<td>{'Gate' if e['source'] == 'gate' else 'Rider told us'}</td></tr>"
        for e in reversed(entries)) or '<tr><td colspan="9">No bikes recorded yet.</td></tr>'
    return f"""{warning}{problems}<div class="stats">
<section><b>{r['entries']}</b>entries</section>
<section><b>{r['had_to_move']} of {r['moved_known']}</b>had to move another bike</section>
<section><b>{wait}</b>average wait</section></div>{findings}
<section><div class="head"><h2>All bikes</h2><a class="button" href="/data.csv">Download data.csv</a></div>
<div class="scroll"><table class="list"><tr><th>Date</th><th>Course</th><th>Spot</th><th>Came in</th><th>Planned</th><th>Left</th>
<th>Bikes moved</th><th>Minutes waited</th><th>From</th></tr>{lines}</table></div></section>
<section><h2>Leaving compared with the plan</h2><table><tr><th>Course</th><th>Entries</th><th>Average</th></tr>{departments}</table></section>"""


def reply_page(query):
    departments = "".join(f"<option>{escape(d)}</option>" for d in parking.DEPARTMENTS)
    places = "".join(f"<option value={p}>{p.title()}</option>" for p in parking.RIDER_PLACES)
    return f"""<section><h2>Add what a rider told you</h2>
<p class="soft">Only for a real trip on a known date. No names or number plates. Leave unknown answers blank.</p>
<form method="post" action="/reply">{once()}<div class="two">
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
        f'<input type="hidden" name="was" value="{escape(name)}"><input name="name" value="{escape(name)}" aria-label="Department">'
        f'<input type="time" name="time" value="{t}" aria-label="Class ends">'
        f'<input name="brings" value="{parking.BIKES.get(name, "")}" inputmode="numeric" aria-label="Bikes it brings">'
        for name, t in [*parking.DEPARTMENTS.items(), ("", ""), ("", "")])
    rows = "".join(
        f"<tr><th>{name}</th>" + "".join(
            f'<td><input name="{floor}-{letter}" value="{parking.SIZES[f"{floor}-{letter}"]}" inputmode="numeric" '
            f'aria-label="{name} row {letter}"></td>' for letter in parking.ROW_SIZES) + "</tr>"
        for floor, name in parking.FLOORS.items())
    exits = "".join(f'<label class="tile"><input type="radio" name="exit_row" value="{x}"{" checked" if x == parking.EXIT_ROW else ""}>'
                    f"<span>Row {x}</span></label>" for x in "ABC")
    return f"""<form method="post" action="/settings">
<section><h2>When each class ends</h2><p class="soft">Change a name to rename it: its old entries move to
the new name. Clear a name to remove it. Use the empty lines to add a new one.</p>
<div class="pairs"><b>Department</b><b>Class ends</b><b>Bikes</b>{departments}</div>
<p class="soft">Bikes is about how many bikes each department brings. It decides who goes in front and who goes at the back
on the gate sign. Leave all of them blank if you do not know.</p></section>
<section><h2>How many bikes fit in each row</h2><p class="soft">Use 0 to close a row.</p>
<div class="scroll"><table class="sizes"><tr><th></th>{"".join(f"<th>Row {x}</th>" for x in parking.ROW_SIZES)}</tr>{rows}</table></div>
<fieldset><legend>Which row is level with the exit?</legend><div class="tiles">{exits}</div></fieldset>
<label>How many bikes stand in one line, one behind the other? <input name="depth" value="{parking.DEPTH}" inputmode="numeric" required></label>
<p class="soft">Use 1 if every bike can leave without moving another one.</p></section>
<button class="go">Save settings</button></form>"""


def login_page(query):
    return """<section class="login"><h2>Guard sign in</h2><form method="post" action="/login">
<label>PIN <input type="password" name="pin" inputmode="numeric" autocomplete="off" autofocus required></label>
<button class="go">Sign in</button></form></section>"""


GUARD_PAGES = {"/": gate_page, "/sign": sign_page, "/history": history_page, "/reply": reply_page, "/settings": settings_page}


# ---------- WHAT EACH BUTTON DOES ----------
# Each one returns (page to show next, message).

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


def do_reply(get):
    e = parking.add_reply(*[get(n) for n in (
        "date", "department", "place", "time_in", "planned_out",
        "actual_out", "bikes_moved", "wait_minutes")])
    return "/reply", f"Saved as entry {e['id']}"


def do_settings(get):
    renamed = {old: new.strip() for old, new in zip(get.all("was"), get.all("name")) if old and new.strip() not in ("", old)}
    parking.save_settings(zip(get.all("name"), get.all("time")),
                          {row: get(row) for row in parking.SIZES}, get("exit_row"), get("depth") or parking.DEPTH,
                          {name.strip(): count for name, count in zip(get.all("name"), get.all("brings"))}, renamed)
    return "/settings", "Settings saved"


def do_end_day(get):
    return "/", f"{bikes(parking.end_day())} marked as gone"


def do_undo_end_day(get):
    return "/", f"{bikes(parking.undo_end_day())} parked again"


GUARD_ACTIONS = {"/park": do_park, "/out": do_out, "/undo": do_undo,
                 "/reply": do_reply, "/settings": do_settings,
                 "/end-day": do_end_day, "/undo-end-day": do_undo_end_day}


def do_once(action, get):
    """Do what the button does, unless this very form was already sent. Then give the same answer again."""
    number = get("once")
    if number and number in DONE:
        return DONE[number]
    answer = action(get)
    if number:
        DONE[number] = answer
        while len(DONE) > 200:
            del DONE[next(iter(DONE))]  # the oldest one
    return answer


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
        pass  # keep the window with the PIN easy to read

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
            if path == "/login":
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

        action = GUARD_ACTIONS.get(path)
        if not action:
            return self.send_error(404)
        if not self.is_guard():
            return self.go("/login", error="Please sign in")
        try:
            with DATA_LOCK:
                url, message = do_once(action, get)
            self.go(url, ok=message)
        except ValueError as problem:
            self.go(path if path in GUARD_PAGES else "/", error=str(problem))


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


def use_demo():
    """Skip the PIN, show the banner and add the page with the real findings."""
    global DEMO
    import findings
    DEMO = True
    GUARD_LINKS.append(("/findings", "Real findings"))
    GUARD_PAGES["/findings"] = lambda query: findings.PAGE


def main():
    parser = argparse.ArgumentParser(description="PES bike parking website")
    parser.add_argument("--share", action="store_true", help="let Suraj open it on a phone on the same Wi-Fi")
    parser.add_argument("--open", action="store_true", help="open it in the browser")
    parser.add_argument("--demo", action="store_true", help="made-up bikes in a temporary folder")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()

    port = args.port or (DEMO_PORT if args.demo else PORT)
    if args.demo:
        import demo
        use_demo()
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
        print(f"Suraj: http://{address}:{port}   PIN: {get_pin()}")
    print("Press Ctrl+C to stop.", flush=True)
    if args.open:
        webbrowser.open(f"http://localhost:{port}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
