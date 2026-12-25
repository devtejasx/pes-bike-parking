"""The "Real findings" page of the demo: what 20 real riders said, and what the simulation shows."""
from html import escape

import parking
import simulate


def real_trips():
    """The riders in data.csv, also while the demo itself uses made-up bikes."""
    folder = parking.FOLDER
    parking.use_folder(parking.HERE)
    try:
        return [e for e in parking.load() if e["source"] == "rider"]
    finally:
        parking.use_folder(folder)


def time(text):
    hours, minutes = map(int, text.split(":"))
    return f"{hours % 12 or 12}:{minutes:02d} {'PM' if hours > 11 else 'AM'}"


def bars(rows, unit):
    """rows is [(name, value, what the tooltip says, highlighted)]."""
    top = max(value for _, value, _, _ in rows) or 1
    return '<div class="bars">' + "".join(
        f'<span>{escape(name)}</span><div title="{escape(name)}: {value} {unit}. {escape(tip)}">'
        f'<i class="{"now" if now else ""}" style="width:{100 * value / top:.1f}%"></i><b>{value}</b></div>'
        for name, value, tip, now in rows) + "</div>"


def make_page():
    trips = real_trips()
    r = parking.report(trips)
    groups = [(name.replace(parking.EARLY, time(parking.EARLY)), moved, f"{count} riders", False)
              for name, count, moved in r["groups"] if count]
    moved = parking.average([int(e["bikes_moved"]) for e in trips if e["bikes_moved"] != ""])
    day = [row for row in simulate.saved() if (row["bikes"], row["line"], row["follow"]) == ("300", "5", "1.0")]
    ways = [(row["way"], float(row["moved"]), f"{float(row['had_to_move']):.0%} of riders had to move a bike", i > 2)
            for i, row in enumerate(day)]
    lines = "".join(
        f"<tr><td>{escape(e['department'])}</td><td>{e['spot'].title()}</td><td>{time(e['time_in'])}</td>"
        f"<td>{time(e['planned_out'])}</td><td>{time(e['actual_out'])}</td><td>{e['bikes_moved']}</td>"
        f"<td>{e['wait_minutes'] or 'Not known'}</td></tr>" for e in trips)
    return f"""<section><h1>What {len(trips)} real riders told me</h1>
<p>On 23 December 2026 I asked {len(trips)} riders from 6 departments at PES University about their trip that day. These
answers are real. The bikes in the rest of this demo are made up.</p></section>
<div class="stats"><section><b>{r['had_to_move']} of {r['moved_known']}</b>had to move other bikes to get out</section>
<section><b>{moved}</b>bikes moved, on average</section>
<section><b>{r['average_wait']} min</b>average wait</section></div>
<section><h2>Leaving early is much harder</h2><p class="soft">Bikes moved per rider, on average</p>{bars(groups[:2], "bikes moved")}</section>
<section><h2>Parking near the exit did not help</h2><p class="soft">Bikes moved per rider, on average</p>{bars(groups[2:], "bikes moved")}
<p>My first rule was to put early leavers near the exit. These answers made me doubt it, so I tested it.</p></section>
<section><h2>So I compared five ways to park</h2>
<p class="soft">Simulated, not measured: bikes moved per rider on a day with 300 bikes, in lines of 5. Green is what the tool does now.</p>
{bars(ways, "bikes moved")}
<p>If bikes stand in lines, my first rule is no better than no order at all. What matters is who stands in front of whom.
Now the guard's screen never puts a bike in front of one that leaves earlier, if it can. The gate sign says
the same in a simple way: late leavers at the back of a line, early leavers in front.</p></section>
<section><h2>What this does not prove</h2><ul>
<li>It is one day and {len(trips)} riders I know, from memory.</li>
<li>The simulation assumes lines of 5 bikes. With longer lines, or a nearly full parking, the gain is smaller.</li>
<li>The guard has not used the tool at the gate yet. That needs the college's permission.</li></ul></section>
<section><details><summary>All {len(trips)} trips</summary><div class="scroll"><table class="list"><tr><th>Course</th><th>Parked</th><th>Came in</th>
<th>Planned</th><th>Left</th><th>Bikes moved</th><th>Minutes waited</th></tr>{lines}</table></div></details></section>"""


PAGE = make_page()
