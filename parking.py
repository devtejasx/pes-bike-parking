"""Rules and storage for the parking tool. No web code in here."""
import csv
import io
import json
import os
import re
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

FLOORS = {"G": "Ground floor", "F": "First floor"}

# How many bikes each department brings, like {"BTech": 120, ...}. Empty means not known yet.
BIKES = {}

# How many bikes fit in each row, by eye, not counted yet. The same on both floors.
#
#         D  AAAAAAAAAAAAAAAAAAAA  E
#   EXIT  D  BBBBBBBBBBBBBBBBBBBB  E      spot 1 of A, B and C is at the exit side
#         D  CCCCCCCCCCCCCCCCCCCC  E      spot 1 of D and E is at the top
#
ROW_SIZES = {"A": 60, "B": 60, "C": 60, "D": 20, "E": 20}

# A row is made of lines. In a line, bikes stand one behind the other, so only the front one can
# leave freely. With 5 bikes in a line, spots 1 to 5 are the first line: 1 is the front, 5 the back.
# ASSUMPTION, NOT CHECKED YET. Use 1 if every bike can leave on its own.
DEPTH = 5

# Which row is level with the exit: A, B or C. ASSUMPTION, NOT CHECKED YET.
EXIT_ROW = "B"

MIN_ENTRIES = 20  # the report warns when there are fewer than this
MIN_TO_LEARN = 3  # real leaving times needed before we trust them over the timetable
MIN_TO_SIZE = 100  # bikes logged at the gate before we trust them for how many each department brings
EARLY = "15:00"   # the report compares people who left before this with people who left later


def distance(row, number, sizes):
    """How far a spot is from the exit, counted in bike widths: along, plus up or down."""
    height = max(sizes["D"], sizes["E"], 3)
    level = {"A": 1, "B": (height + 1) / 2, "C": height}
    if row == "D":
        along, up = 0, number
    elif row == "E":
        along, up = max(sizes["A"], sizes["B"], sizes["C"]) + 1, number
    else:
        along, up = number, level[row]
    return along + abs(up - level[EXIT_ROW])


def make_spots():
    """Every spot name, NEAREST THE EXIT FIRST. Both floors are equally near the one gate."""
    spots = []
    for floor in FLOORS:
        sizes = {row: SIZES[f"{floor}-{row}"] for row in ROW_SIZES}
        for row, size in sizes.items():
            spots += [(distance(row, n, sizes), f"{floor}-{row}{n:02d}") for n in range(1, size + 1)]
    return [name for _, name in sorted(spots, key=lambda spot: spot[0])]


def make_lines():
    """Every line as a list of spots from front to back, THE LINE NEAREST THE EXIT FIRST."""
    lines = [[f"{row}{n:02d}" for n in range(first, min(first + DEPTH, size + 1))]
             for row, size in SIZES.items() for first in range(1, size + 1, DEPTH)]
    order = {spot: i for i, spot in enumerate(SPOTS)}
    return sorted(lines, key=lambda line: order[line[0]])


SIZES = {f"{floor}-{row}": size for floor in FLOORS for row, size in ROW_SIZES.items()}
SPOTS = make_spots()
LINES = make_lines()
REMOVED = []            # departments taken off the list. Their old entries still count
SETTINGS_PROBLEM = ""   # what the pages say when settings.json cannot be used

HERE = os.path.dirname(os.path.abspath(__file__))


def use_folder(folder):
    """Where data.csv, settings.json and pin.txt live. The demo and the tests use another one."""
    global FOLDER, DATA_FILE, SETTINGS_FILE, PIN_FILE
    FOLDER = folder
    DATA_FILE = os.path.join(folder, "data.csv")
    SETTINGS_FILE = os.path.join(folder, "settings.json")
    PIN_FILE = os.path.join(folder, "pin.txt")


use_folder(os.environ.get("PARKING_FOLDER", HERE))
clock = datetime.now  # the demo replaces this


def use_settings(departments, sizes, exit_row, depth=5, bikes=(), removed=()):
    global DEPARTMENTS, SIZES, EXIT_ROW, DEPTH, BIKES, REMOVED, SPOTS, LINES
    DEPARTMENTS, SIZES, EXIT_ROW = dict(departments), dict(sizes), exit_row
    DEPTH, BIKES, REMOVED = depth, dict(bikes), list(removed)
    SPOTS = make_spots()
    LINES = make_lines()


def settings():
    """What use_settings needs to put everything back."""
    return DEPARTMENTS, SIZES, EXIT_ROW, DEPTH, BIKES, REMOVED


def load_settings():
    """Use settings.json. If it is damaged, start with the usual settings and say so."""
    global SETTINGS_PROBLEM
    SETTINGS_PROBLEM = ""
    if not os.path.exists(SETTINGS_FILE):
        return
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        checked = check_settings(saved["departments"].items(), saved["sizes"], saved["exit_row"],
                                 saved.get("depth", 5), saved.get("bikes", {}))
        use_settings(*checked, [str(name) for name in saved.get("removed", [])])
    except (ValueError, KeyError, TypeError, AttributeError):  # half a file, or edited by hand
        SETTINGS_PROBLEM = "settings.json is damaged, so the starting settings are in use. Check them and press Save settings."


def check_settings(departments, sizes, exit_row, depth=5, bikes=()):
    """Return clean settings in the order use_settings wants, or raise ValueError saying what is wrong."""
    times, counts = {}, {}
    for name, time in departments:
        name = name.strip()
        if name:
            if name in times:
                raise ValueError(f"{name} is there twice")
            times[name] = clean_time(time, f"Time for {name}")
    for row in SIZES:
        text = str(sizes.get(row, "")).strip()
        if not text.isdecimal() or int(text) > 99:
            raise ValueError(f"Row {row} must be a number from 0 to 99")
        counts[row] = int(text)
    if not times or not sum(counts.values()):
        raise ValueError("At least one department and one spot are needed")
    if exit_row not in ("A", "B", "C"):
        raise ValueError("Choose which row is level with the exit")
    if not str(depth).strip().isdecimal() or not 1 <= int(depth) <= 20:
        raise ValueError("Bikes in one line must be a number from 1 to 20")
    brought = {name: clean_count(dict(bikes).get(name, ""), f"Bikes from {name}", 9999) for name in times}
    if any(brought.values()) and not all(brought.values()):
        raise ValueError("Type how many bikes every department brings, or leave them all blank")
    brought = {name: int(count) for name, count in brought.items() if count}
    if brought and not sum(brought.values()):
        raise ValueError("At least one department must bring bikes")
    return times, counts, exit_row, int(depth), brought


def save_settings(departments, sizes, exit_row, depth=5, bikes=(), renamed=None, now=None):
    """departments is [(name, time)], sizes is {"G-A": "60", ...}. A row with 0 is closed.

    depth is how many bikes stand in one line. bikes is {department: how many it brings}, or empty.
    renamed is {old name: new name}. Old entries move to the new name, so no history is lost.
    """
    global SETTINGS_PROBLEM
    times, counts, exit_row, depth, brought = check_settings(departments, sizes, exit_row, depth, bikes)
    renamed = {old: new for old, new in (renamed or {}).items() if old in DEPARTMENTS and new in times}
    entries = load()
    for e in entries:
        e["department"] = renamed.get(e["department"], e["department"])
    for e in parked_now(entries, (now or clock()).strftime("%Y-%m-%d")):
        row, number = e["spot"][:3], int(e["spot"][3:])
        if number > counts.get(row, 0):
            raise ValueError(f"{e['spot']} still has a bike in it, so it cannot be removed")
        if e["department"] not in times:
            raise ValueError(f"{e['department']} still has bikes parked, so it cannot be removed")
    if renamed:
        save(entries)  # before the new names are used, so the old rows are still understood
    gone = {*REMOVED, *DEPARTMENTS} - set(times) - set(renamed)
    write_safely(SETTINGS_FILE, json.dumps({"departments": times, "sizes": counts, "exit_row": exit_row,
                                            "depth": depth, "bikes": brought, "removed": sorted(gone)}, indent=2))
    use_settings(times, counts, exit_row, depth, brought, sorted(gone))
    SETTINGS_PROBLEM = ""


def write_safely(path, text):
    """Write a new file first and then swap it in, so a crash cannot leave half a file."""
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
        f.write(text)
    os.replace(path + ".tmp", path)


# ---------- STORAGE ----------

COLUMNS = ["id", "date", "department", "suggested_spot", "spot", "time_in",
           "planned_out", "actual_out", "bikes_moved", "wait_minutes", "source"]
# spot is like F-B09: first floor, row B, spot 9. For riders it is near, middle or far.
# actual_out is blank while a bike is parked. "unknown" means it left but nobody marked when.
# source is "gate" (logged live with this tool) or "rider" (a rider's reply)
UNKNOWN = "unknown"


def left_at(e):
    """The real leaving time, or "" if it is not known."""
    return "" if e["actual_out"] == UNKNOWN else e["actual_out"]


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
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS)
    writer.writeheader()
    writer.writerows(entries)
    csv.writer(out).writerows(values for _, _, values in bad)
    write_safely(DATA_FILE, out.getvalue())


# ---------- CHECKING INPUT ----------

RIDER_PLACES = ("near", "middle", "far")
MAX_COUNT = 300  # more bikes moved, or minutes waited, than this is a typing mistake


def clean_time(text, name):
    try:
        return datetime.strptime(text.strip(), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError(f"{name} must be a time like 13:30")


def clean_count(text, name, limit=MAX_COUNT):
    text = str(text).strip()
    if text == "":
        return ""  # unknown stays blank, it does not become 0
    if not text.isdecimal():
        raise ValueError(f"{name} must be a whole number")
    if int(text) > limit:
        raise ValueError(f"{name} is too big ({text}). The limit is {limit}")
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
    if day.date() > clock().date():
        raise ValueError("date is in the future")
    e["date"] = day.strftime("%Y-%m-%d")
    if e["department"] not in DEPARTMENTS and e["department"] not in REMOVED:
        raise ValueError(f"unknown department '{e['department']}'")
    if e["source"] not in ("gate", "rider"):
        raise ValueError("source must be gate or rider")
    if e["source"] == "gate" and not re.fullmatch(r"[GF]-[A-E]\d\d", e["spot"]):
        raise ValueError(f"spot '{e['spot']}' must look like F-B09")
    if e["source"] == "rider" and e["spot"] not in RIDER_PLACES:
        raise ValueError("spot for a rider must be near, middle or far")
    e["time_in"] = clean_time(e["time_in"], "time_in")
    e["planned_out"] = clean_time(e["planned_out"], "planned_out")
    if left_at(e):
        e["actual_out"] = clean_time(e["actual_out"], "actual_out")
        if e["actual_out"] < e["time_in"]:
            raise ValueError("actual_out is before time_in")
    if e["planned_out"] <= e["time_in"]:
        raise ValueError("planned_out is not after time_in")
    e["bikes_moved"] = clean_count(e["bikes_moved"], "bikes_moved")
    e["wait_minutes"] = clean_count(e["wait_minutes"], "wait_minutes")
    return e


# ---------- LEARNING FROM data.csv ----------

def leaving_times(entries):
    """When each department really leaves.

    Uses the middle real leaving time once there are enough of them.
    Until then it uses the finishing time from the settings. Today is left out,
    because the first bikes to leave today are only the early ones.
    """
    today = clock().strftime("%Y-%m-%d")
    times = {}
    for name, timetable in DEPARTMENTS.items():
        real = [left_at(e) for e in entries
                if e["department"] == name and left_at(e) and e["date"] != today]
        times[name] = median_low(real) if len(real) >= MIN_TO_LEARN else timetable
    return times


# ---------- THE MAIN RULE ----------

def parked_now(entries, today):
    return [e for e in entries
            if e["source"] == "gate" and e["date"] == today and not e["actual_out"]]


def taken_spots(entries, today):
    """{spot: entry} for every bike parked now."""
    return {e["spot"]: e for e in parked_now(entries, today)}


def group_number(leaving, usual=None):
    """0 for the earliest leaving time, then 1 and so on. The pages use it to pick a colour."""
    times = sorted(set((usual or DEPARTMENTS).values()))
    return min(sum(1 for t in times if t < leaving), len(times) - 1)


def free_place(line, taken):
    """The place furthest back that a new bike can still reach. None if the front is already taken."""
    place = None
    for spot in line:
        if spot in taken:
            break
        place = spot
    return place


def suggest(leaving, taken):
    """The best empty spot, or None when everything is full. taken is {spot: the bike in it}.

    A bike should not stand in front of one that leaves earlier. So take the line where it blocks
    the fewest bikes. One that leaves at the same time counts as half, because either can go first.
    If lines are equal, take the one whose next bike leaves soonest after this one, so that lines
    with room for early leavers are kept for them. Then take the line nearest the exit.
    """
    best = None
    for rank, line in enumerate(LINES):
        place = free_place(line, taken)
        if not place:
            continue
        behind = [taken[spot]["planned_out"] for spot in line if spot in taken]
        blocks = sum(1 if time < leaving else 0.5 if time == leaving else 0 for time in behind)
        gap = abs(minutes(min(behind)) - minutes(leaving)) if behind else 24 * 60
        if best is None or (blocks, gap, rank) < best[0]:
            best = (blocks, gap, rank), place
    if best:
        return best[1]
    # Every line is closed at the front. A gap further in is better than nothing.
    return next((spot for spot in SPOTS if spot not in taken), None)


# ---------- THE GATE SIGN ----------

def bikes_brought(entries=()):
    """{department: how many bikes it brings}. Suraj's numbers, else the bikes logged at the gate, else all equal."""
    if BIKES:
        return BIKES
    today = clock().strftime("%Y-%m-%d")
    logged = [e["department"] for e in entries if e["source"] == "gate" and e["date"] != today]
    counts = {name: logged.count(name) for name in DEPARTMENTS}
    return counts if sum(counts.values()) >= MIN_TO_SIZE else dict.fromkeys(DEPARTMENTS, 1)


def sign(entries=()):
    """What the sign says: (time, departments in front, departments at the back, places at the back of a line).

    Riders cannot see when other bikes leave, so the sign uses two groups. The time that splits them
    is the one that puts about half of all bikes in each group.
    """
    usual, bikes = leaving_times(entries), bikes_brought(entries)
    total = sum(bikes.values())

    def late(time):
        return sum(bikes[d] for d in usual if usual[d] >= time) / total

    times = sorted(set(usual.values()))
    split = min(times[1:] or times, key=lambda time: abs(late(time) - 0.5))
    before = max([time for time in times if time < split], default="00:00")
    rounded = f"{split[:3]}{'30' if split[3:] >= '30' else '00'}"  # 15:30 is easier to read on a sign than 15:35
    split = rounded if rounded > before else split
    front = [d for d in sorted(usual, key=usual.get) if usual[d] < split]
    back = [d for d in sorted(usual, key=usual.get) if usual[d] >= split]
    places = min(max(round(DEPTH * late(split)), 1), max(DEPTH - 1, 1))
    return split, front, back, places


# ---------- ACTIONS ----------

def next_id(entries):
    return str(max((int(e["id"]) for e in entries), default=0) + 1)


def park(department, planned_out="", spot="", now=None):
    """Log a bike coming in. spot is only given if it did not follow the advice."""
    now = now or clock()
    today, time_in = now.strftime("%Y-%m-%d"), now.strftime("%H:%M")
    check_department(department)
    entries = load()
    usual = leaving_times(entries)
    leaving = clean_time(planned_out or usual[department], "Leaving time")
    if leaving <= time_in:
        raise ValueError("Leaving time must be later than now. Please choose another time.")

    taken = taken_spots(entries, today)
    suggested = suggest(leaving, taken)
    if suggested is None:
        raise ValueError("Parking is full")
    spot = spot or suggested
    if spot not in SPOTS:
        raise ValueError(f"There is no spot {spot}")
    if spot in taken:
        raise ValueError(f"{spot} already has a bike in it")

    entry = dict(id=next_id(entries), date=today, department=department,
                 suggested_spot=suggested, spot=spot, time_in=time_in,
                 planned_out=leaving, actual_out="", bikes_moved="",
                 wait_minutes="", source="gate")
    save(entries + [entry])
    return entry


def ticket_at(spot, now=None):
    """The ticket of the bike in this spot. Typing f b9 finds F-B09."""
    typed = re.fullmatch(r"([GF])([A-E])(\d{1,2})", re.sub(r"[^A-Z0-9]", "", spot.upper()))
    name = f"{typed[1]}-{typed[2]}{int(typed[3]):02d}" if typed else spot.strip()
    e = taken_spots(load(), (now or clock()).strftime("%Y-%m-%d")).get(name)
    if not e:
        raise ValueError(f"No bike is parked at {name or 'that spot'}")
    return e["id"]


def leave(ticket, bikes_moved="", wait_minutes="", now=None):
    now = now or clock()
    entries = load()
    for e in parked_now(entries, now.strftime("%Y-%m-%d")):
        if e["id"] == str(ticket).strip():
            e["bikes_moved"] = clean_count(bikes_moved, "Bikes moved")
            e["wait_minutes"] = clean_count(wait_minutes, "Minutes waited")
            e["actual_out"] = now.strftime("%H:%M")
            save(entries)
            return e
    raise ValueError("No parked bike has that ticket number today")


def undo_leave(ticket, now=None):
    """Put back a bike that was marked as gone by mistake."""
    today = (now or clock()).strftime("%Y-%m-%d")
    entries = load()
    for e in entries:
        if e["id"] == str(ticket).strip() and e["date"] == today and e["actual_out"] and e["source"] == "gate":
            if e["spot"] in taken_spots(entries, today):
                raise ValueError(f"Another bike is in {e['spot']} now, so this cannot be undone")
            e["actual_out"] = e["bikes_moved"] = e["wait_minutes"] = ""
            save(entries)
            return e
    raise ValueError("That cannot be undone")


def end_day():
    """Mark every bike that nobody marked out, today and before. The leaving time is not known, so it is not made up."""
    entries = load()
    left = [e for e in entries if e["source"] == "gate" and not e["actual_out"]]
    for e in left:
        e["actual_out"] = UNKNOWN
    if left:
        save(entries)
    return len(left)


def undo_end_day(now=None):
    """Put today's bikes back if End of day was pressed too early."""
    today = (now or clock()).strftime("%Y-%m-%d")
    entries = load()
    taken, back = taken_spots(entries, today), 0
    for e in entries:
        if e["source"] == "gate" and e["date"] == today and e["actual_out"] == UNKNOWN and e["spot"] not in taken:
            e["actual_out"] = ""
            back += 1
    if back:
        save(entries)
    return back


def cancel(ticket, now=None):
    """Remove a bike that was logged by mistake."""
    now = now or clock()
    entries = load()
    for e in parked_now(entries, now.strftime("%Y-%m-%d")):
        if e["id"] == str(ticket).strip():
            save([other for other in entries if other is not e])
            return e
    raise ValueError("No parked bike has that ticket number today")


def add_reply(date, department, place, time_in, planned_out,
              actual_out="", bikes_moved="", wait_minutes="", now=None):
    """Save what a rider told us about one real, dated trip."""
    now = now or clock()
    try:
        day = datetime.strptime(date.strip(), "%Y-%m-%d")
    except ValueError:
        raise ValueError("A date is needed. Leave out trips with no date.")
    if day.date() > now.date():
        raise ValueError("The date is in the future")
    check_department(department)
    if place not in RIDER_PLACES:
        raise ValueError("Choose where the bike was parked")
    time_in = clean_time(time_in, "Time parked")
    planned_out = clean_time(planned_out, "Planned leaving time")
    actual_out = clean_time(actual_out, "Actual leaving time") if actual_out else ""
    if planned_out <= time_in or (actual_out and actual_out <= time_in):
        raise ValueError("Leaving time must be later than the time parked")

    entries = load()
    entry = dict(id=next_id(entries), date=day.strftime("%Y-%m-%d"),
                 department=department, suggested_spot="", spot=place,
                 time_in=time_in, planned_out=planned_out,
                 actual_out=actual_out,
                 bikes_moved=clean_count(bikes_moved, "Bikes moved"),
                 wait_minutes=clean_count(wait_minutes, "Minutes waited"),
                 source="rider")
    save(entries + [entry])
    return entry


# ---------- REPORT ----------

def minutes(text):
    hours, mins = text.split(":")
    return int(hours) * 60 + int(mins)


def average(numbers):
    return round(sum(numbers) / len(numbers), 1) if numbers else None


def moved_by_group(entries):
    """[(group, how many entries, average bikes moved)]. Blank answers are left out, not counted as 0."""
    groups = [(f"Left before {EARLY}", lambda e: e["actual_out"] < EARLY),
              (f"Left at {EARLY} or later", lambda e: e["actual_out"] >= EARLY),
              ("Parked near the exit", lambda e: e["spot"] == "near"),
              ("Parked in the middle", lambda e: e["spot"] == "middle"),
              ("Parked far inside", lambda e: e["spot"] == "far")]
    known = [e for e in entries if e["bikes_moved"] != "" and left_at(e)]
    result = []
    for name, belongs in groups:
        moved = [int(e["bikes_moved"]) for e in known if belongs(e)]
        result.append((name, len(moved), average(moved)))
    return result


def near_did_not_help(groups):
    """True if bikes near the exit were not easier to take out than bikes far inside."""
    found = {name: (count, moved) for name, count, moved in groups}
    (near, near_moved), (far, far_moved) = found["Parked near the exit"], found["Parked far inside"]
    return min(near, far) >= MIN_TO_LEARN and near_moved >= far_moved


def report(entries):
    moved = [int(e["bikes_moved"]) for e in entries if e["bikes_moved"] != ""]
    waits = [int(e["wait_minutes"]) for e in entries if e["wait_minutes"] != ""]
    departments = []
    for name in DEPARTMENTS:
        mine = [e for e in entries if e["department"] == name]
        late = [minutes(e["actual_out"]) - minutes(e["planned_out"])
                for e in mine if left_at(e)]
        departments.append((name, len(mine), average(late)))
    groups = moved_by_group(entries)
    return {
        "entries": len(entries),
        "enough": len(entries) >= MIN_ENTRIES,
        "moved_known": len(moved),
        "had_to_move": sum(1 for m in moved if m > 0),
        "average_wait": average(waits),
        "departments": departments,
        "groups": groups,
        "near_did_not_help": near_did_not_help(groups),
    }


def print_report():
    entries, bad = read_file()
    r = report(entries)
    if SETTINGS_PROBLEM:
        print(f"WARNING: {SETTINGS_PROBLEM}")
    print(f"Entries used: {r['entries']}   Bad rows skipped: {len(bad)}")
    for line, reason, _ in bad:
        print(f"  Line {line}: {reason}")
    if not r["enough"]:
        print(f"WARNING: fewer than {MIN_ENTRIES} entries. Do not trust this yet.")
    print(f"Had to move a bike: {r['had_to_move']} of {r['moved_known']} who answered")
    if r["average_wait"] is not None:
        print(f"Average wait: {r['average_wait']} minutes")
    if r["moved_known"]:
        print("\nBIKES MOVED, ON AVERAGE")
        for name, count, moved in r["groups"]:
            if count:
                print(f"  {name:24} {moved:4}   ({count} entries)")
    if r["near_did_not_help"]:
        print("  Parking near the exit did not help, so the tool looks at who stands in front of whom instead.")
    print("\nWHO LEAVES WHEN")
    usual = leaving_times(entries)
    for name, time in sorted(usual.items(), key=lambda item: item[1]):
        print(f"  {name:12} {time}   ({'timetable' if time == DEPARTMENTS[name] else 'real leaving times'})")
    split, front, back, places = sign(entries)
    print("\nWHAT THE GATE SIGN SAYS")
    print(f"  Leaving at {split} or later ({', '.join(back)}): park at the back of a line, in the last {places} of {DEPTH} places.")
    print(f"  Leaving before {split} ({', '.join(front) or 'nobody'}): park in front, where the back is already full.")


load_settings()

if __name__ == "__main__":
    print_report()
