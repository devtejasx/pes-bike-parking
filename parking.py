"""Rules and storage for the parking tool. No web code in here."""
import csv
import json
import os
import secrets
from datetime import datetime
from statistics import median_low

# ---------- STARTING SETTINGS (Suraj can change them on the Settings page) ----------

# When each department finishes.
DEPARTMENTS = {
    "BTech": "13:15",
    "BCA": "14:00",
    "BBA": "14:00",
    "Design": "15:00",
    "Psychology": "15:15",
    "Law": "16:00",
}

FLOORS = ["G", "F1"]  # ground floor, first floor
HORIZONTAL_ROWS = 3
HORIZONTAL_CAPACITY = 60  # "almost 60" by eye, not counted yet
VERTICAL_ROWS = 2
VERTICAL_CAPACITY = 20

MIN_ENTRIES = 20  # the report warns when there are fewer than this
MIN_TO_LEARN = 3  # real leaving times needed before we trust them over the timetable


def make_rows():
    """Every row as (name, capacity), NEAREST THE EXIT FIRST.

    Both floors are equally near the one gate, which is both entry and exit, so
    each row is followed by the same row on the other floor.
    ASSUMPTION, NOT CHECKED YET: on each floor the order is H1, V1, H2, V2, H3.
    """
    rows = []
    for n in range(1, HORIZONTAL_ROWS + 1):
        rows += [(f"{floor}-H{n}", HORIZONTAL_CAPACITY) for floor in FLOORS]
        if n <= VERTICAL_ROWS:
            rows += [(f"{floor}-V{n}", VERTICAL_CAPACITY) for floor in FLOORS]
    return rows


ROWS = make_rows()
TOTAL = sum(capacity for _, capacity in ROWS)

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.environ.get("PARKING_FOLDER", HERE)
DATA_FILE = os.path.join(FOLDER, "data.csv")
SETTINGS_FILE = os.path.join(FOLDER, "settings.json")


def use_settings(departments, rows):
    global DEPARTMENTS, ROWS, TOTAL
    DEPARTMENTS = dict(departments)
    ROWS = [(name, capacity) for name, capacity in rows]
    TOTAL = sum(capacity for _, capacity in ROWS)


def load_settings():
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        use_settings(saved["departments"], saved["rows"])


def save_settings(department_text, row_text, now=None):
    """Each box has one item per line: 'BTech 13:15' and 'G-H1 60'."""
    departments, rows = {}, {}
    for line in department_text.splitlines():
        if line.strip():
            name, _, time = line.strip().rpartition(" ")
            name = name.strip()
            if not name or name in departments:
                raise ValueError(f"Check this department line: {line.strip()}")
            departments[name] = clean_time(time, f"Time for {name}")
    for line in row_text.splitlines():
        if line.strip():
            name, _, capacity = line.strip().rpartition(" ")
            name = name.strip()
            if not name or name in rows or not capacity.isdecimal() or int(capacity) < 1:
                raise ValueError(f"Check this row line: {line.strip()}")
            rows[name] = int(capacity)
    if not departments or not rows:
        raise ValueError("At least one department and one row are needed")
    today = (now or datetime.now()).strftime("%Y-%m-%d")
    for e in parked_now(load(), today):
        if e["row"] not in rows:
            raise ValueError(f"{e['row']} still has bikes in it, so it cannot be removed")
        if e["department"] not in departments:
            raise ValueError(f"{e['department']} still has bikes parked, so it cannot be removed")
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({"departments": departments, "rows": list(rows.items())}, f, indent=2)
    use_settings(departments, rows.items())

# ---------- STORAGE ----------

COLUMNS = ["id", "date", "department", "suggested_row", "row", "time_in",
           "planned_out", "blocked_at", "actual_out", "bikes_moved",
           "wait_minutes", "source", "code"]
# source is "gate" (logged live with this tool) or "rider" (a rider's reply)
# code is the secret part of a student's ticket link. It is wiped when they leave.


def read_file():
    """Return (good entries, bad rows). One bad row never stops the tool.

    A bad row is (line number, reason, the row as it was typed).
    """
    good, bad, seen = [], [], set()
    if not os.path.exists(DATA_FILE):
        return good, bad
    with open(DATA_FILE, newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.reader(f)
        header = [name.strip() for name in next(reader, COLUMNS)]
        for values in reader:
            if not any(v.strip() for v in values):
                continue  # an empty line
            try:
                if len(values) != len(header):
                    raise ValueError(f"has {len(values)} values, expected {len(header)}")
                row = dict(zip(header, [v.strip() for v in values]))
                entry = check_row({c: row.get(c, "") for c in COLUMNS})
                if entry["id"] in seen:
                    raise ValueError(f"id {entry['id']} is used twice")
                seen.add(entry["id"])
                good.append(entry)
            except ValueError as problem:
                bad.append((reader.line_num, str(problem), values))
    return good, bad


def load():
    return read_file()[0]


def save(entries):
    bad = read_file()[1]  # keep bad rows at the end so a person can fix them
    temp = DATA_FILE + ".tmp"
    with open(temp, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(entries)
        csv.writer(f).writerows(values for _, _, values in bad)
    os.replace(temp, DATA_FILE)  # a crash cannot leave half a file


# ---------- CHECKING INPUT ----------

MAX_COUNT = 300  # more bikes moved, or minutes waited, than this is a typing mistake


def clean_time(text, name):
    try:
        return datetime.strptime(text.strip(), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError(f"{name} must be a time like 13:30")


def clean_count(text, name):
    text = str(text).strip()
    if text == "":
        return ""  # unknown stays blank, it does not become 0
    if not text.isdecimal():
        raise ValueError(f"{name} must be a whole number")
    if int(text) > MAX_COUNT:
        raise ValueError(f"{name} is too big ({text}). The limit is {MAX_COUNT}")
    return str(int(text))


def check_department(department):
    if department not in DEPARTMENTS:
        raise ValueError("Choose a department from the list")


def check_row(e):
    """Check one row of data.csv. Raises ValueError saying what is wrong."""
    if not e["id"].isdecimal():
        raise ValueError("id must be a number")
    try:
        day = datetime.strptime(e["date"], "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"date '{e['date']}' must look like 2026-12-23")
    if day.date() > datetime.now().date():
        raise ValueError("date is in the future")
    e["date"] = day.strftime("%Y-%m-%d")
    if e["department"] not in DEPARTMENTS:
        raise ValueError(f"unknown department '{e['department']}'")
    if not e["row"]:
        raise ValueError("row is missing")
    if e["source"] not in ("gate", "rider"):
        raise ValueError("source must be gate or rider")
    e["time_in"] = clean_time(e["time_in"], "time_in")
    e["planned_out"] = clean_time(e["planned_out"], "planned_out")
    for name in ("actual_out", "blocked_at"):
        if e[name]:
            e[name] = clean_time(e[name], name)
            if e[name] < e["time_in"]:
                raise ValueError(f"{name} is before time_in")
    if e["planned_out"] <= e["time_in"]:
        raise ValueError("planned_out is not after time_in")
    e["bikes_moved"] = clean_count(e["bikes_moved"], "bikes_moved")
    e["wait_minutes"] = clean_count(e["wait_minutes"], "wait_minutes")
    return e


# ---------- LEARNING FROM data.csv ----------

def leaving_times(entries):
    """When each department really leaves.

    Uses the middle real leaving time once there are enough of them.
    Until then it uses the finishing time from the settings.
    """
    times = {}
    for name, timetable in DEPARTMENTS.items():
        real = [e["actual_out"] for e in entries
                if e["department"] == name and e["actual_out"]]
        times[name] = median_low(real) if len(real) >= MIN_TO_LEARN else timetable
    return times


# ---------- THE MAIN RULE ----------

def parked_now(entries, today):
    return [e for e in entries
            if e["source"] == "gate" and e["date"] == today and not e["actual_out"]]


def count_by_row(entries, today):
    counts = {name: 0 for name, _ in ROWS}
    for e in parked_now(entries, today):
        if e["row"] in counts:
            counts[e["row"]] += 1
    return counts


def start_row(leaving, usual=None):
    """Where a bike leaving at this time should start looking for space.

    The parking is cut into equal parts, one per department leaving time.
    The earliest leaving time gets the part nearest the exit.
    """
    times = sorted(set((usual or DEPARTMENTS).values()))
    earlier = sum(1 for t in times if t < leaving)
    part = min(earlier, len(times) - 1)
    target_space = part * TOTAL // len(times)

    passed = 0
    for index, (_, capacity) in enumerate(ROWS):
        passed += capacity
        if target_space < passed:
            return index
    return len(ROWS) - 1


def suggest(leaving, counts, usual=None):
    """Best row with space, or None when everything is full."""
    start = start_row(leaving, usual)
    # First try further from the exit, then come back towards the exit.
    order = list(range(start, len(ROWS))) + list(range(start - 1, -1, -1))
    for index in order:
        name, capacity = ROWS[index]
        if counts.get(name, 0) < capacity:
            return name
    return None


# ---------- ACTIONS ----------

def next_id(entries):
    return str(max((int(e["id"]) for e in entries), default=0) + 1)


def park(department, planned_out="", row="", now=None):
    """Log a bike coming in. row is only given if it did not follow the advice."""
    now = now or datetime.now()
    today, time_in = now.strftime("%Y-%m-%d"), now.strftime("%H:%M")
    check_department(department)
    entries = load()
    usual = leaving_times(entries)
    leaving = clean_time(planned_out or usual[department], "Leaving time")
    if leaving <= time_in:
        raise ValueError("Leaving time must be later than now. Please enter one.")

    counts = count_by_row(entries, today)
    suggested = suggest(leaving, counts, usual)
    if suggested is None:
        raise ValueError("Parking is full")
    row = row or suggested
    capacity = dict(ROWS)
    if row not in capacity:
        raise ValueError("Unknown row")
    if counts[row] >= capacity[row]:
        raise ValueError(f"{row} is full")

    entry = dict(id=next_id(entries), date=today, department=department,
                 suggested_row=suggested, row=row, time_in=time_in,
                 planned_out=leaving, blocked_at="", actual_out="",
                 bikes_moved="", wait_minutes="", source="gate",
                 code=secrets.token_urlsafe(12))
    save(entries + [entry])
    return entry


def leave(ticket, bikes_moved="", wait_minutes="", now=None):
    now = now or datetime.now()
    entries = load()
    for e in parked_now(entries, now.strftime("%Y-%m-%d")):
        if e["id"] == str(ticket).strip():
            e["bikes_moved"] = clean_count(bikes_moved, "Bikes moved")
            typed = clean_count(wait_minutes, "Minutes waited")
            if typed:
                e["wait_minutes"] = typed
            elif is_blocked(e):
                e["wait_minutes"] = waited(e, now)
            e["actual_out"] = now.strftime("%H:%M")
            e["code"] = ""
            save(entries)
            return e
    raise ValueError("No parked bike has that ticket number today")


def is_blocked(entry):
    """Asked for help and nobody has marked it done yet."""
    return bool(entry["blocked_at"]) and entry["wait_minutes"] == ""


def waited(entry, now):
    return str(max(0, minutes(now.strftime("%H:%M")) - minutes(entry["blocked_at"])))


def find_by_code(code, now=None):
    today = (now or datetime.now()).strftime("%Y-%m-%d")
    for e in parked_now(load(), today):
        if code and e["code"] == code:
            return e
    return None


def change_parked(ticket, change, now):
    """Run change(entry) on one parked bike and save it."""
    entries = load()
    for e in parked_now(entries, now.strftime("%Y-%m-%d")):
        if e["id"] == str(ticket).strip():
            change(e)
            save(entries)
            return e
    raise ValueError("No parked bike has that ticket number today")


def ask_help(ticket, now=None):
    now = now or datetime.now()

    def change(e):
        if not e["blocked_at"] or not is_blocked(e):
            e["blocked_at"], e["wait_minutes"] = now.strftime("%H:%M"), ""
    return change_parked(ticket, change, now)


def help_done(ticket, now=None):
    now = now or datetime.now()

    def change(e):
        if is_blocked(e):
            e["wait_minutes"] = waited(e, now)
    return change_parked(ticket, change, now)


def cancel(ticket, now=None):
    """Remove a bike that was logged by mistake."""
    now = now or datetime.now()
    entries = load()
    for e in parked_now(entries, now.strftime("%Y-%m-%d")):
        if e["id"] == str(ticket).strip():
            save([other for other in entries if other is not e])
            return e
    raise ValueError("No parked bike has that ticket number today")


def add_reply(date, department, place, time_in, planned_out,
              actual_out="", bikes_moved="", wait_minutes="", now=None):
    """Save what a rider told us about one real, dated trip."""
    now = now or datetime.now()
    try:
        day = datetime.strptime(date.strip(), "%Y-%m-%d")
    except ValueError:
        raise ValueError("A date is needed. Leave out trips with no date.")
    if day.date() > now.date():
        raise ValueError("The date is in the future")
    check_department(department)
    if place not in ["near", "middle", "far"] + [name for name, _ in ROWS]:
        raise ValueError("Choose where the bike was parked")
    time_in = clean_time(time_in, "Time parked")
    planned_out = clean_time(planned_out, "Planned leaving time")
    actual_out = clean_time(actual_out, "Actual leaving time") if actual_out else ""
    if planned_out <= time_in or (actual_out and actual_out <= time_in):
        raise ValueError("Leaving time must be later than the time parked")

    entries = load()
    entry = dict(id=next_id(entries), date=day.strftime("%Y-%m-%d"),
                 department=department, suggested_row="", row=place,
                 time_in=time_in, planned_out=planned_out, blocked_at="",
                 actual_out=actual_out,
                 bikes_moved=clean_count(bikes_moved, "Bikes moved"),
                 wait_minutes=clean_count(wait_minutes, "Minutes waited"),
                 source="rider", code="")
    save(entries + [entry])
    return entry


# ---------- REPORT ----------

def minutes(text):
    hours, mins = text.split(":")
    return int(hours) * 60 + int(mins)


def average(numbers):
    return round(sum(numbers) / len(numbers), 1) if numbers else None


def report(entries):
    moved = [int(e["bikes_moved"]) for e in entries if e["bikes_moved"] != ""]
    waits = [int(e["wait_minutes"]) for e in entries if e["wait_minutes"] != ""]
    departments = []
    for name in DEPARTMENTS:
        mine = [e for e in entries if e["department"] == name]
        late = [minutes(e["actual_out"]) - minutes(e["planned_out"])
                for e in mine if e["actual_out"]]
        departments.append((name, len(mine), average(late)))
    return {
        "entries": len(entries),
        "enough": len(entries) >= MIN_ENTRIES,
        "moved_known": len(moved),
        "had_to_move": sum(1 for m in moved if m > 0),
        "average_wait": average(waits),
        "departments": departments,
    }


def print_report():
    entries, bad = read_file()
    r = report(entries)
    print(f"Entries used: {r['entries']}   Bad rows skipped: {len(bad)}")
    for line, reason, _ in bad:
        print(f"  Line {line}: {reason}")
    if not r["enough"]:
        print(f"WARNING: fewer than {MIN_ENTRIES} entries. Do not trust this yet.")
    print(f"Had to move a bike: {r['had_to_move']} of {r['moved_known']} who answered")
    print("\nWHERE EACH DEPARTMENT SHOULD PARK (when empty)")
    usual = leaving_times(entries)
    for name, time in sorted(usual.items(), key=lambda item: item[1]):
        real = sum(1 for e in entries if e["department"] == name and e["actual_out"])
        why = f"from {real} real leaving times" if real >= MIN_TO_LEARN else "timetable only"
        print(f"  {name:11} leaves {time}  ->  {suggest(time, {}, usual)}   ({why})")


load_settings()

if __name__ == "__main__":
    print_report()
