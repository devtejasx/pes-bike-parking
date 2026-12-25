# PES bike parking

**[Open the live demo](https://pes-bike-parking.vercel.app)** (made-up bikes, and only you see what you change) ·
[What 20 real riders told me](https://pes-bike-parking.vercel.app/findings) ·
[3-minute video](https://www.loom.com/share/cfea4524013b4c2ca710b4f04c875dce)

A tool for **Suraj, the parking guard at PES University, Bangalore**. Bikes get blocked because there is
no order: anyone parks anywhere, so people who leave early get stuck. Suraj asks each student their
department and leaving time, and the tool shows the exact spot to park at. It never puts a bike in front
of one that leaves earlier, if it can. It also prints a sign for the gate, because everyone arrives for
8 AM and one guard cannot ask them all.

![The guard's screen: the spot to park at, and a map of both floors](screenshots/gate.png)

On a phone the answer comes first, and the map shows one row at a time:

<img src="screenshots/phone.png" alt="The same screen on a phone" width="560">

I spoke to Suraj on 22 December 2026 at 5 PM. Suraj said there is no order in the parking,
people from every department park anywhere, and it is very chaotic when bikes are taken out.

## Run it

Needs Python 3 and nothing else.

On Windows, double-click `start.bat`. It opens Suraj's page in the browser. Or type:

    python parking.py          prints the answer from data.csv
    python app.py              the website, on this computer only
    python app.py --share      the website, so Suraj can also open it on a phone on the same Wi-Fi
    python app.py --demo       try it with made-up bikes, kept away from data.csv
    python simulate.py         compares five ways of parking
    python test_parking.py     runs the tests

`app.py` prints the address and Suraj's PIN. The PIN is in `pin.txt`, which must not go on
Git. Change it by editing that file.

## How a day works

**The 8 AM rush:** open "Gate sign", print it and put it at the gate. Riders who leave late park at
the back of a line, and riders who leave early park in front. Nobody has to be asked.

**Any other time, or when a rider leaves at an unusual time:**

1. A student arrives. Suraj taps their department and asks when they will leave. The time
   their class ends is already chosen, so he only changes it if the answer is different.
2. He taps "Give a spot". A spot such as **F-B09** (first floor, row B, line 2, place 4 from the front) shows
   in yellow at the top and is outlined on the map. If it was a mistake, he taps "Undo last".
3. If the student wants another spot, Suraj taps an empty one on the map first.
4. When a bike leaves, Suraj taps it on the map, enters how many bikes were moved and how
   long the student waited, and taps "Bike out".
5. When the parking is empty, he opens "End of day" and marks the forgotten bikes as gone. Their leaving time is
   saved as `unknown`, not made up.

## How it picks a spot

Each row is made of lines of 5 bikes, one behind the other. Only the front bike can leave freely.

1. In every line, look at the place furthest back that can still be reached.
2. Count the bikes behind it that leave earlier, because the new bike would block them. A bike that leaves at the
   same time counts as half, because either can go first. Take the line with the lowest count.
3. If lines are equal, take the one whose next bike leaves soonest after the new one. That keeps the other
   lines free for people who leave earlier. Then take the line nearest the exit.

The usual leaving time of a department is the middle real leaving time in `data.csv` from earlier days once
there are 3, otherwise the timetable.

**The sign** cannot know when each bike leaves, so it uses two groups. It splits the departments so that about half
of the bikes are in each group. How many bikes a department brings comes from the Settings page, or from 100 bikes
logged at the gate, and until then every department counts the same.

## Why I changed the rule

My first rule gave each leaving time an equal part of the parking, the earliest nearest the exit. But my 20 riders
did not get out faster near the exit, so I tested five ways in a simulation (`simulate.py`). It fills the parking in
a random order and counts how many bikes each rider must move to get out:

| Way of parking | 300 bikes | 420 bikes, nearly full |
|---|---|---|
| No order, like today | 0.75 | 0.97 |
| Nearest the exit, my first rule | 0.85 | 0.94 |
| Same leaving time in one line | 0.99 | 0.99 |
| **Gate sign:** late at the back, early in front | **0.39** | **0.60** |
| **Guard's screen:** never in front of an earlier bike | **0.12** | **0.45** |

If bikes stand in lines, my first rule is no better than no order. Putting people who leave together in one line
does not help either, because they still leave in a random order. What matters is who stands in front.

This is a simulation, not a measurement. The lines of 5 are my assumption. With longer lines the gain is much
smaller: in nearly full lines of 15, no order gives 3.28 and the guard's screen 2.66. So short lines matter as much
as the order. If only 7 of 10 riders follow the guard's screen, 0.12 becomes 0.26.

## Bad rows

A bad row in `data.csv` is skipped, and the line number and reason are shown. It
stays in the file so it can be fixed. Dates must look like 2026-12-23. Excel may
change them when saving, so edit the file in a text editor.

## Data

`data.csv` has one line per bike, with no names or number plates. Unknown answers are blank.
`gate` = logged live with this tool. `rider` = a rider told me about a dated trip.

How I collected it: on 23 December 2026 I asked 20 riders from 6 departments about their trip that
day and wrote it on paper. It was typed in from my page. It is from memory, not measured. More in `fieldwork.md`.

## Real output

What `python parking.py` prints for those 20 entries. A day's trips are used from the next day, so
this is the output from 24 December on. BBA has only 2 entries, so it still uses the timetable.

    Entries used: 20   Bad rows skipped: 0
    Had to move a bike: 14 of 20 who answered
    Average wait: 11.4 minutes

    BIKES MOVED, ON AVERAGE
      Left before 15:00         5.6   (10 entries)
      Left at 15:00 or later    1.1   (10 entries)
      Parked near the exit      3.7   (7 entries)
      Parked in the middle      3.7   (6 entries)
      Parked far inside         2.7   (7 entries)
      Parking near the exit did not help, so the tool looks at who stands in front of whom instead.

    WHO LEAVES WHEN
      BTech        13:50   (real leaving times)
      BBA          14:00   (timetable)
      BCA          14:30   (real leaving times)
      Design       15:35   (real leaving times)
      Psychology   15:50   (real leaving times)
      Law          16:30   (real leaving times)

    WHAT THE GATE SIGN SAYS
      Leaving at 15:30 or later (Design, Psychology, Law): park at the back of a line, in the last 2 of 5 places.
      Leaving before 15:30 (BTech, BBA, BCA): park in front, where the back is already full.

So leaving early really is harder: people who left before 3 PM moved about 5 times as many bikes. But
parking near the exit did not help.

## Changing it

- **Class times, how many bikes each department brings, row sizes, bikes in one line and the exit row:** on the Settings
  page. Renaming a department there also renames it in its old entries.
- **The other numbers** are at the top of `parking.py`: `EARLY` (what counts as leaving early),
  `MIN_ENTRIES` (when the report stops warning), `MIN_TO_LEARN` (how many real leaving times it needs
  before it trusts them more than the timetable) and `MIN_TO_SIZE` (the same for how many bikes a department brings).
- **The online demo** is `api/index.py`. It runs the same website, but keeps each visitor's changes in their own browser.

## What it gets wrong

- **Suraj has not used it at the gate yet.** That needs the college's permission, which I do not have.
  So nothing here proves that it reduces blocked bikes. A small trial would be the next step.
- **Row sizes are estimates by eye**, not a count of real bikes.
- **The lines of 5 are a guess.** The first floor was packed many bikes deep, but part of the ground floor has a lane with
  spots side by side, where nobody is blocked. This should be counted before the tool is used.
- **Where the exit and the rows are is assumed**, not checked: the exit is level with row B, row D is
  next to it and row E is at the far end. The exit row and row sizes can be changed on the Settings page.
- Entry and exit are the same gate. The tool plans where bikes park, not the crowd at the gate.
- It only knows about bikes that were given a spot. If many were not, the empty spots are wrong.
- A bike that leaves without "Bike out" keeps its spot until "End of day" is pressed, or until midnight.
- **The new rule is only tested in a simulation.** The simulation gives fewer moved bikes than my riders told me, so the
  real lines are probably longer than 5.
- The spots have no numbers painted on them, so riders must count the lines.
- On the sign, riders have to see for themselves that the back of a line is full.
- Riders' replies are from memory, not measured.
- It cannot make anyone park where it says.

## Video

[Watch the 3-minute video](https://www.loom.com/share/cfea4524013b4c2ca710b4f04c875dce). It shows the first version, from
23 December, with a colour zone for each department. The live demo is the newer version.
