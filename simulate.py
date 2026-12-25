"""Which way of parking blocks the fewest bikes? Run: python simulate.py      Save the result: python simulate.py --save

This is a simulation, not a measurement. It assumes that bikes stand in lines, one behind the other,
so to leave you must move every bike in front of yours that is still there. My 20 riders said the same:
people who left early moved many bikes, and parking near the exit did not help.

- Riders arrive in a random order, and every department brings about the same number of bikes.
- They plan to leave when their class ends, and really leave a bit later. How much later is taken from
  the 20 real trips in data.csv.
"""
import csv
import os
import random
import sys

import parking

DAYS = 20
RESULT_FILE = os.path.join(parking.HERE, "simulation.csv")
COLUMNS = ["bikes", "line", "follow", "way", "moved", "had_to_move"]


# ---------- WAYS TO PARK ----------
# Each one gets the leaving time and the bikes that are in, and returns a spot.

def no_order(leaving, taken, pick):
    """Today: any line with room, as far back as possible."""
    places = [place for line in parking.LINES if (place := parking.free_place(line, taken))]
    return pick.choice(places or [spot for spot in parking.SPOTS if spot not in taken])


def near_exit(leaving, taken, pick):
    """My first rule: an equal part of the parking for each leaving time, the earliest nearest the exit."""
    times = sorted(set(parking.DEPARTMENTS.values()))
    start = times.index(leaving) * len(parking.SPOTS) // len(times)
    return next(spot for spot in parking.SPOTS[start:] + parking.SPOTS[:start][::-1] if spot not in taken)


def together(leaving, taken, pick):
    """Every line gets bikes that leave at the same time, filled from the back."""
    best = None
    for rank, line in enumerate(parking.LINES):
        place = parking.free_place(line, taken)
        if place:
            others = sum(1 for spot in line if spot in taken and taken[spot]["planned_out"] != leaving)
            same = sum(1 for spot in line if spot in taken and taken[spot]["planned_out"] == leaving)
            if best is None or (others, -same, rank) < best[0]:
                best = (others, -same, rank), place
    return best[1] if best else no_order(leaving, taken, pick)


def gate_sign(leaving, taken, pick):
    """The sign: late leavers at the back of a line, early leavers in front, where the back is full."""
    split, _, _, places = parking.sign()
    good = []
    for line in parking.LINES:
        place = parking.free_place(line, taken)
        if place and (line.index(place) >= len(line) - places) == (leaving >= split):
            good.append(place)
    return pick.choice(good) if good else no_order(leaving, taken, pick)


def guard_screen(leaving, taken, pick):
    """What the tool does now: the same code that gives a real bike its spot."""
    return parking.suggest(leaving, taken)


WAYS = {"No order, like today": no_order,
        "Nearest the exit (my first rule)": near_exit,
        "Same leaving time in one line": together,
        "Gate sign: late at the back, early in front": gate_sign,
        "Guard's screen: never in front of an earlier bike": guard_screen}


# ---------- THE SIMULATION ----------

def real_delays():
    """How many minutes later than planned my riders really left."""
    return [parking.minutes(e["actual_out"]) - parking.minutes(e["planned_out"])
            for e in parking.load() if e["source"] == "rider" and parking.left_at(e)]


def one_day(way, bikes, follow, delays, pick):
    """Fill the parking and empty it again. Returns how many bikes each rider had to move."""
    line_of = {spot: line for line in parking.LINES for spot in line}
    taken = {}
    for _ in range(bikes):
        leaving = parking.DEPARTMENTS[pick.choice(list(parking.DEPARTMENTS))]
        method = way if pick.random() < follow else no_order
        spot = method(leaving, taken, pick)
        taken[spot] = {"planned_out": leaving, "leaves": parking.minutes(leaving) + pick.choice(delays) + pick.random()}
    moved = []
    for spot in sorted(taken, key=lambda s: taken[s]["leaves"]):
        line = line_of[spot]
        moved.append(sum(1 for other in line[:line.index(spot)] if other in taken))
        del taken[spot]
    return moved


def try_way(way, bikes=300, line=5, follow=1.0, days=DAYS):
    """(bikes moved per rider, share of riders who had to move any). Always gives the same answer."""
    before = parking.settings()
    delays, pick = real_delays(), random.Random(1)
    try:
        parking.use_settings(*before[:3], line, before[4], before[5])
        moved = [m for _ in range(days) for m in one_day(WAYS[way], bikes, follow, delays, pick)]
    finally:
        parking.use_settings(*before)
    return round(sum(moved) / len(moved), 2), round(sum(1 for m in moved if m) / len(moved), 2)


def every_case():
    """(bikes, bikes in one line, share who follow, way) for each line of the result."""
    for way in WAYS:
        yield 300, 5, 1.0, way
        yield 420, 5, 1.0, way
    for way in list(WAYS)[-2:]:
        yield 300, 5, 0.7, way
    for line in (10, 15):
        for way in (list(WAYS)[0], *list(WAYS)[-2:]):
            yield 420, line, 1.0, way


def saved():
    with open(RESULT_FILE, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def main():
    rows = []
    for bikes, line, follow, way in every_case():
        moved, share = try_way(way, bikes, line, follow)
        rows.append(dict(zip(COLUMNS, (bikes, line, follow, way, moved, share))))
        print(f"{bikes} bikes, lines of {line:2}, {follow:4.0%} follow it   {way:50} {moved:5.2f} moved   {share:4.0%} had to", flush=True)
    if "--save" in sys.argv:
        with open(RESULT_FILE, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, COLUMNS)
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
