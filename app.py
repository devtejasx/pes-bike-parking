"""Web page for the parking tool. Run: python app.py"""
import csv
import hmac
import io
import os
import secrets
import socket
import sys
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
PIN_FILE = os.path.join(parking.FOLDER, "pin.txt")
SESSIONS = set()               # guards who are signed in, until the app restarts
DATA_LOCK = threading.Lock()   # one change at a time, so two bikes cannot clash
PIN_LOCK = threading.Lock()    # one PIN try at a time


def get_pin():
    """Read the guard PIN. The first run makes a random one."""
    if not os.path.exists(PIN_FILE):
        with open(PIN_FILE, "w", encoding="utf-8") as f:
            f.write(f"{secrets.randbelow(1_000_000):06d}")
    with open(PIN_FILE, encoding="utf-8") as f:
        return f.read().strip()


CSS = """
*{box-sizing:border-box}
body{margin:0;font:17px/1.5 system-ui,sans-serif;background:#f3f5f4;color:#17231e}
header{background:#124734;color:#fff;padding:14px 16px}
header b{font-size:20px}
nav{display:flex;gap:18px;margin-top:8px;flex-wrap:wrap}
nav a{color:#d5e8df;text-decoration:none;padding:4px 0}
nav a.on{color:#fff;border-bottom:3px solid #f2b632}
main{max-width:860px;margin:auto;padding:16px}
section{background:#fff;border:1px solid #d8dfdb;border-radius:8px;padding:16px;margin-bottom:16px}
h2{margin:0 0 10px;font-size:19px}
label{display:block;margin:10px 0;font-weight:600}
input,select,textarea{display:block;width:100%;font:inherit;padding:10px;margin-top:4px;border:1px solid #8a9891;border-radius:6px;background:#fff;color:inherit}
button{font:inherit;font-weight:700;background:#124734;color:#fff;border:0;border-radius:6px;padding:12px 20px;margin-top:8px;cursor:pointer}
table{width:100%;border-collapse:collapse}
th,td{text-align:left;padding:7px 6px;border-bottom:1px solid #e4e9e6}
.two{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:16px}
.msg{padding:14px 16px;border-radius:8px;margin-bottom:16px;font-size:20px;font-weight:700;background:#d9f0e3}
.bad{background:#fbdeda}.warn{background:#fff0c9;font-size:16px;font-weight:400}
.bar{background:#e4e9e6;height:12px;border-radius:3px;min-width:70px}.bar i{display:block;height:12px;background:#2f8f68;border-radius:3px}
.depts{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px}.depts button{margin:0;padding:18px 8px;font-size:18px}
.place{font-size:44px;font-weight:800;line-height:1.1;margin:8px 0}
.alert{background:#fbdeda;border-color:#c9483a}.alert form,td form{display:inline}
button.red{background:#b3372a}button.small{padding:6px 12px;margin:0;font-size:15px}
.wide{width:100%}
.scroll{overflow-x:auto}small{color:#53625b}
"""


def options(values, blank=None):
    first = f'<option value="">{escape(blank)}</option>' if blank else ""
    return first + "".join(f"<option>{escape(v)}</option>" for v in values)


GUARD_LINKS = [("/gate", "Gate"), ("/reply", "Add rider reply"),
               ("/report", "Report"), ("/settings", "Settings")]


def page(path, body, query, guard):
    links = ""
    for url, name in GUARD_LINKS if guard else [("/", "Park my bike"), ("/login", "Guard")]:
        links += f'<a href="{url}"{" class=on" if url == path else ""}>{name}</a>'
    message = ""
    if query.get("ok"):
        message = f'<div class="msg" role="status">{escape(query["ok"][0])}</div>'
    if query.get("error"):
        message = f'<div class="msg bad" role="alert">{escape(query["error"][0])}</div>'
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>PES bike parking</title><style>{CSS}</style>"
            f"<header><b>PES bike parking</b><nav>{links}</nav></header>"
            f"<main>{message}{body}</main></html>")


def place_name(row):
    """G-H2 becomes 'Ground floor, horizontal row 2'. Other names stay as they are."""
    floor, _, line = row.partition("-")
    floors = {"G": "Ground floor", "F1": "First floor"}
    kinds = {"H": "horizontal", "V": "vertical"}
    if floor in floors and line[:1] in kinds and line[1:].isdecimal():
        return f"{floors[floor]}, {kinds[line[0]]} row {line[1:]}"
    return row


def department_buttons():
    return '<div class="depts">' + "".join(
        f'<button name="department" value="{escape(d)}">{escape(d)}</button>'
        for d in parking.DEPARTMENTS) + "</div>"


# ---------- STUDENT PAGES ----------

def student_page():
    counts = parking.count_by_row(parking.load(), datetime.now().strftime("%Y-%m-%d"))
    free = parking.TOTAL - sum(counts.values())
    return f"""<section><h2>Where should I park?</h2>
<form method="post" action="/checkin">
<label>Leaving time today <small>(blank = when your department finishes)</small>
<input type="time" name="planned_out"></label>
<p><b>Tap your department</b></p>{department_buttons()}</form>
<p><small>{free} of {parking.TOTAL} spaces free, counting only bikes that checked in.
No name or number plate is needed.</small></p></section>"""


def ticket_page(e):
    code = f'<input type="hidden" name="code" value="{escape(e["code"])}">'
    if parking.is_blocked(e):
        help_box = f"""<section class="alert"><h2>Suraj has been told</h2>
<p>You asked for help at {e['blocked_at']}. Please wait near your bike.</p></section>"""
    else:
        help_box = f"""<section><h2>Is your bike blocked?</h2>
<form method="post" action="/help">{code}<button class="red wide">Call Suraj to my bike</button></form></section>"""
    return f"""<section><p>Ticket {e['id']}. Park your bike in:</p>
<div class="place">{escape(place_name(e['row']))}</div>
<p>Leaving at {e['planned_out']}. Keep this page open, or open the site again on this phone.</p></section>
{help_box}
<section><h2>Leaving now?</h2><form method="post" action="/checkout">{code}
<label>How many bikes had to be moved? <small>(0 if none)</small><input name="bikes_moved" inputmode="numeric"></label>
<button class="wide">I have left</button></form></section>"""


# ---------- GUARD PAGES ----------

def login_page():
    return """<section><h2>Guard sign in</h2><form method="post" action="/login">
<label>PIN<input type="password" name="pin" inputmode="numeric" autocomplete="off" required></label>
<button>Sign in</button></form></section>"""


def ticket_button(action, ticket, text, style=""):
    return (f'<form method="post" action="{action}"><input type="hidden" name="ticket" value="{ticket}">'
            f'<button class="small {style}">{text}</button></form>')


def gate_page():
    today = datetime.now().strftime("%Y-%m-%d")
    entries = parking.load()
    counts = parking.count_by_row(entries, today)
    parked = parking.parked_now(entries, today)
    names = [name for name, _ in parking.ROWS]

    blocked = [e for e in parked if parking.is_blocked(e)]
    alerts = "".join(
        f'<section class="alert"><h2>Blocked: ticket {e["id"]}, {escape(place_name(e["row"]))}</h2>'
        f'<p>{escape(e["department"])}, asked at {e["blocked_at"]}</p>'
        f'{ticket_button("/helped", e["id"], "Bike is free now")}</section>' for e in blocked)
    usual = parking.leaving_times(entries)
    board = "".join(
        f"<tr><td>{escape(d)}</td><td>{t}</td><td><b>{escape(place_name(parking.suggest(t, counts, usual) or 'Full'))}</b></td></tr>"
        for d, t in sorted(usual.items(), key=lambda item: item[1]))
    rows = "".join(
        f'<tr><td>{escape(n)}</td><td>{counts[n]} / {c}</td><td><div class="bar"><i style="width:{counts[n] * 100 // c}%"></i></div></td></tr>'
        for n, c in parking.ROWS)
    bikes = "".join(
        f"<tr><td>{e['id']}</td><td>{escape(e['department'])}</td><td>{escape(e['row'])}</td><td>{e['planned_out']}</td>"
        f"<td>{ticket_button('/out', e['id'], 'Left')} {ticket_button('/cancel', e['id'], 'Mistake', 'red')}</td></tr>"
        for e in sorted(parked, key=lambda e: e["planned_out"])) or '<tr><td colspan="5">No bikes checked in today.</td></tr>'

    return f"""
<div id="alerts" aria-live="assertive">{alerts}</div>
<div class="two">
<section><h2>Bike coming in</h2><form method="post" action="/park">
<label>Leaving time <small>(blank = department finishing time)</small><input type="time" name="planned_out"></label>
<label>Row used <small>(only if not the suggested one)</small><select name="row">{options(names, "Suggested row")}</select></label>
<p><b>Tap the department</b></p>{department_buttons()}</form></section>
<section><h2>Bike going out</h2><form method="post" action="/out">
<label>Ticket number<input name="ticket" inputmode="numeric" required></label>
<label>Bikes that had to be moved<input name="bikes_moved" inputmode="numeric"></label>
<label>Minutes waited<input name="wait_minutes" inputmode="numeric"></label>
<button>Bike left</button></form></section>
</div>
<div id="live">
<section><h2>Where to send each department now</h2>
<table><tr><th>Department</th><th>Usually leaves</th><th>Send to</th></tr>{board}</table></section>
<section><h2>Parked now: {len(parked)} of {parking.TOTAL}</h2><div class="scroll">
<table><tr><th>Ticket</th><th>Department</th><th>Row</th><th>Leaving</th><th></th></tr>{bikes}</table></div></section>
<section><h2>Space in each row</h2><table><tr><th>Row</th><th>Bikes</th><th>Filled</th></tr>{rows}</table></section>
</div>
<script>
// Every 5 seconds, refresh the alerts and lists but not the boxes being typed in.
setInterval(async () => {{
  try {{
    const answer = await fetch("/gate");
    const fresh = new DOMParser().parseFromString(await answer.text(), "text/html");
    if (!fresh.getElementById("alerts")) {{ location = "/login"; return; }}
    for (const id of ["alerts", "live"]) {{
      const now = document.getElementById(id), next = fresh.getElementById(id);
      if (now.innerHTML !== next.innerHTML) now.innerHTML = next.innerHTML;
    }}
    const waiting = document.querySelectorAll("#alerts section").length;
    document.title = (waiting ? "(" + waiting + " blocked) " : "") + "PES bike parking";
  }} catch (problem) {{ document.title = "NOT CONNECTED"; }}
}}, 5000);
</script>"""


def settings_page():
    departments = "\n".join(f"{d} {t}" for d, t in parking.DEPARTMENTS.items())
    rows = "\n".join(f"{n} {c}" for n, c in parking.ROWS)
    return f"""<section><h2>Settings</h2><form method="post" action="/settings">
<label>Departments and finishing times <small>(one per line)</small>
<textarea name="departments" rows="7">{escape(departments)}</textarea></label>
<label>Rows and how many bikes fit <small>(one per line, NEAREST THE EXIT FIRST)</small>
<textarea name="rows" rows="11">{escape(rows)}</textarea></label>
<p><small>To close a row, delete its line. To change the order, move the lines.</small></p>
<button>Save settings</button></form></section>"""


def reply_page():
    places = ["near", "middle", "far"] + [name for name, _ in parking.ROWS]
    return f"""<section><h2>Add a rider's reply</h2>
<p>Only for a real trip on a known date. Do not enter names or number plates. Leave unknown answers blank.</p>
<form method="post" action="/reply">
<label>Date<input type="date" name="date" required></label>
<label>Department<select name="department" required>{options(parking.DEPARTMENTS, "Choose")}</select></label>
<label>Where parked<select name="place" required>{options(places, "Choose")}</select></label>
<label>Time parked<input type="time" name="time_in" required></label>
<label>Planned leaving time<input type="time" name="planned_out" required></label>
<label>Actual leaving time<input type="time" name="actual_out"></label>
<label>Bikes that had to be moved<input name="bikes_moved" inputmode="numeric"></label>
<label>Minutes waited<input name="wait_minutes" inputmode="numeric"></label>
<button>Save reply</button></form></section>"""


SHOWN = [c for c in parking.COLUMNS if c != "code"]  # ticket codes stay secret


def data_csv():
    out = io.StringIO()
    writer = csv.DictWriter(out, SHOWN, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(parking.load())
    return out.getvalue()


def report_page():
    entries, bad = parking.read_file()
    r = parking.report(entries)
    problems = ""
    if bad:
        items = "".join(f"<li>Line {line}: {escape(reason)}</li>" for line, reason, _ in bad)
        problems = (f'<section class="alert"><h2>{len(bad)} bad rows were skipped</h2><ul>{items}</ul>'
                    "<p>They are still in data.csv. Fix them there.</p></section>")
    warning = "" if r["enough"] else (
        f'<div class="msg warn">Only {r["entries"]} of {parking.MIN_ENTRIES} entries so far. '
        "Do not draw conclusions yet.</div>")
    wait = "not known" if r["average_wait"] is None else f'{r["average_wait"]} minutes'

    def late(value):
        if value is None:
            return "not known"
        return f"{abs(value)} min {'late' if value > 0 else 'early'}" if value else "on time"

    departments = "".join(
        f"<tr><td>{escape(n)}</td><td>{count}</td><td>{late(value)}</td></tr>"
        for n, count, value in r["departments"])
    heads = "".join(f"<th>{c.replace('_', ' ')}</th>" for c in SHOWN)
    lines = "".join("<tr>" + "".join(f"<td>{escape(e[c])}</td>" for c in SHOWN) + "</tr>"
                    for e in entries)
    return f"""{warning}{problems}<section><h2>Summary</h2><table>
<tr><td>Entries</td><td>{r['entries']}</td></tr>
<tr><td>Riders who had to move a bike</td><td>{r['had_to_move']} of {r['moved_known']} who answered</td></tr>
<tr><td>Average wait, when a wait was recorded</td><td>{wait}</td></tr></table></section>
<section><h2>Leaving compared with the plan</h2><table>
<tr><th>Department</th><th>Entries</th><th>Average</th></tr>{departments}</table></section>
<section><h2>All entries</h2><p><a href="/data.csv">Download as a spreadsheet file</a></p><div class="scroll"><table><tr>{heads}</tr>{lines}</table></div></section>"""


GUARD_PAGES = {"/gate": gate_page, "/reply": reply_page,
               "/report": report_page, "/settings": settings_page}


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
    return "/", "Thank you. Ride safely!"


def do_park(get):
    e = parking.park(get("department"), get("planned_out"), get("row"))
    return "/gate", f"Ticket {e['id']}: {place_name(e['row'])}"


def do_out(get):
    e = parking.leave(get("ticket"), get("bikes_moved"), get("wait_minutes"))
    return "/gate", f"Ticket {e['id']} left at {e['actual_out']}"


def do_helped(get):
    e = parking.help_done(get("ticket"))
    return "/gate", f"Ticket {e['id']} is free. Waited {e['wait_minutes'] or 0} minutes"


def do_cancel(get):
    e = parking.cancel(get("ticket"))
    return "/gate", f"Ticket {e['id']} removed"


def do_reply(get):
    e = parking.add_reply(*[get(n) for n in (
        "date", "department", "place", "time_in", "planned_out",
        "actual_out", "bikes_moved", "wait_minutes")])
    return "/reply", f"Saved as entry {e['id']}"


def do_settings(get):
    parking.save_settings(get("departments"), get("rows"))
    return "/settings", "Settings saved"


STUDENT_ACTIONS = {"/help": do_help, "/checkout": do_checkout}
GUARD_ACTIONS = {"/park": do_park, "/out": do_out, "/helped": do_helped,
                 "/cancel": do_cancel, "/reply": do_reply, "/settings": do_settings}
ERROR_PAGES = {"/reply": "/reply", "/settings": "/settings"}


class Handler(BaseHTTPRequestHandler):
    timeout = 20

    def log_message(self, *args):
        pass  # ticket codes are in the addresses, so do not print them

    def cookie(self, name):
        found = SimpleCookie(self.headers.get("Cookie", "")).get(name)
        return found.value if found else ""

    def is_guard(self):
        return self.cookie("guard") in SESSIONS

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
        self.end_headers()

    def do_GET(self):
        url = urlparse(self.path)
        path, query, guard = url.path, parse_qs(url.query), self.is_guard()
        with DATA_LOCK:
            if path == "/":
                mine = parking.find_by_code(self.cookie("ticket"))
                if mine:
                    return self.go(f"/ticket?code={mine['code']}")
                body = student_page()
            elif path == "/ticket":
                mine = parking.find_by_code(query.get("code", [""])[0])
                if not mine:
                    return self.go("/", error="This ticket is no longer active")
                body = ticket_page(mine)
            elif path == "/login":
                body = login_page()
            elif path in GUARD_PAGES or path == "/data.csv":
                if not guard:
                    return self.go("/login")
                if path == "/data.csv":
                    return self.send_text(data_csv(), "text/csv")
                body = GUARD_PAGES[path]()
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
        form = parse_qs(self.rfile.read(size).decode("utf-8", "replace"))

        def get(name):
            return form.get(name, [""])[0]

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
            return self.go("/gate", cookie=f"guard={session}")

        if path == "/checkin":
            with DATA_LOCK:
                try:
                    # Tapping twice must not take two spaces.
                    e = (parking.find_by_code(self.cookie("ticket"))
                         or parking.park(get("department"), get("planned_out")))
                except ValueError as problem:
                    return self.go("/", error=str(problem))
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
            self.go("/" if path in STUDENT_ACTIONS else ERROR_PAGES.get(path, "/gate"), error=str(problem))


def wifi_address():
    """This computer's address on the Wi-Fi. No data is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        except OSError:
            return "YOUR-COMPUTER-ADDRESS"


if __name__ == "__main__":
    # --share lets phones on the same Wi-Fi open the site.
    share = "--share" in sys.argv
    address = wifi_address() if share else "localhost"
    print(f"Students: http://{address}:{PORT}")
    print(f"Suraj:    http://{address}:{PORT}/gate   PIN: {get_pin()}")
    print("Press Ctrl+C to stop.", flush=True)
    server = ThreadingHTTPServer(("0.0.0.0" if share else "127.0.0.1", PORT), Handler)
    if "--open" in sys.argv:
        webbrowser.open(f"http://localhost:{PORT}/gate")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
