"""Made-up bikes for python app.py --demo. They go in a temporary folder, never in data.csv."""
import random
from datetime import datetime, timedelta

import parking


def fill(folder, bikes=165):
    parking.use_folder(folder)
    # The demo day always starts at 9:30 AM, so it also works in the evening.
    started = datetime.now()
    opening = started.replace(hour=9, minute=30, second=0, microsecond=0)
    parking.clock = lambda: opening + (datetime.now() - started)

    pick = random.Random(7)
    names = list(parking.DEPARTMENTS)
    entries, taken = [], {}
    for i, minute in enumerate(sorted(pick.randrange(0, 104) for _ in range(bikes)), 1):
        department = pick.choice(names)
        leaving = parking.DEPARTMENTS[pick.choice(names) if pick.random() < 0.1 else department]
        spot = parking.suggest(leaving, taken)
        arrived = (opening - timedelta(minutes=105 - minute)).strftime("%H:%M")
        entry = dict.fromkeys(parking.COLUMNS, "")
        entry.update(id=str(i), date=opening.strftime("%Y-%m-%d"), department=department, suggested_spot=spot,
                     spot=spot, time_in=arrived, planned_out=leaving, source="gate")
        if pick.random() < 0.08:
            entry.update(actual_out="09:29", bikes_moved=str(pick.randrange(0, 4)))
        else:
            taken[spot] = entry
        entries.append(entry)
    parking.save(entries)
