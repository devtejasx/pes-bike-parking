# PES bike parking

A tool for **Suraj, the parking guard at PES University, Bangalore**. Bikes get
blocked because there is no order: anyone parks anywhere, so people who leave early get stuck.
Suraj asks each student their department and leaving time, and the tool shows the exact
spot to park at on a map of both floors. It also prints a sign that gives each department
its own area, because everyone arrives for 8 AM and one guard cannot ask them all.

I spoke to Suraj on 22 December 2026 at 5 PM. Suraj said there is no order in the parking,
people from every department park anywhere, and it is very chaotic when bikes are taken out.
The tool creates an order: the bikes that leave first get the spots nearest the exit.

## Run it

Needs Python 3 and nothing else.

On Windows, double-click `start.bat`. It opens Suraj's page in the browser. Or type:

    python parking.py          prints the answer from data.csv
    python app.py              the website, on this computer only
    python app.py --share      the website, so Suraj can also open it on a phone on the same Wi-Fi
    python app.py --demo       try it with made-up bikes, kept away from data.csv
    python test_parking.py     runs the tests

`app.py` prints the address and Suraj's PIN. The PIN is in `pin.txt`, which must not go on
Git. Change it by editing that file.

## How a day works

**The 8 AM rush:** open "Gate sign", print it and put it at the gate. Riders go to their
department's colour without being asked.

**Any other time, or when a rider leaves at an unusual time:**

1. A student arrives. Suraj taps their department and asks when they will leave. The time
   their class ends is already chosen, so he only changes it if the answer is different.
2. He taps "Give a spot". A spot such as **F-B09** (first floor, row B, spot 9) shows in
   yellow and is outlined on the map. If it was a mistake, he taps "Undo last".
3. If the student wants another spot, Suraj taps an empty one on the map first.
4. When a bike leaves, Suraj taps it on the map, enters how many bikes were moved and how
   long the student waited, and taps "Bike out".

## How it picks a spot

1. Take the leaving time. The usual one for a department is the middle real leaving time in
   `data.csv` from earlier days once there are 3, otherwise the timetable.
2. Put all 440 spots in order of walking distance from the exit. There are 2 floors, each
   with rows A, B and C of about 60 bikes, row D of 20 at the exit end and row E of 20 at the
   far end. Both floors count as equally near the gate.
3. Cut that order into equal parts, one per different leaving time. The earliest leavers get
   the part nearest the exit. On the map each part has its own colour.
4. Give the nearest empty spot in that part. If it is full, move away from the exit, then
   come back towards it.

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
this is the output from 24 December. BBA has only 2 entries, so it still uses the timetable.

    Entries used: 20   Bad rows skipped: 0
    Had to move a bike: 14 of 20 who answered
    Average wait: 11.4 minutes

    BIKES MOVED, ON AVERAGE
      Left before 15:00         5.6   (10 entries)
      Left at 15:00 or later    1.1   (10 entries)
      Parked near the exit      3.7   (7 entries)
      Parked in the middle      3.7   (6 entries)
      Parked far inside         2.7   (7 entries)
      WARNING: bikes near the exit were not easier to take out. Test the main rule more.

    WHERE EACH DEPARTMENT SHOULD PARK (numbers start at the exit)
      BTech, leaves 13:50 (real leaving times)
          Ground floor: row A 1-3, row B 1-12, row C 1-2, all of row D
          First floor: row A 1-2, row B 1-12, row C 1-2, all of row D
      BBA, leaves 14:00 (timetable)
          Ground floor: row A 4-15, row B 13-24, row C 3-15
          First floor: row A 3-14, row B 13-24, row C 3-14
      BCA, leaves 14:30 (real leaving times)
          Ground floor: row A 16-27, row B 25-36, row C 16-27
          First floor: row A 15-27, row B 25-36, row C 15-27
      Design, leaves 15:35 (real leaving times)
          Ground floor: row A 28-39, row B 37-49, row C 28-39
          First floor: row A 28-39, row B 37-48, row C 28-39
      Psychology, leaves 15:50 (real leaving times)
          Ground floor: row A 40-52, row B 50-60, row C 40-52
          First floor: row A 40-51, row B 49-60, row C 40-51
      Law, leaves 16:30 (real leaving times)
          Ground floor: row A 53-60, row C 53-60, all of row E
          First floor: row A 52-60, row C 52-60, all of row E

So leaving early really is harder: people who left before 3 PM moved about 5 times as many bikes. But
parking near the exit did not help, so the tool prints a warning about its own main rule.

## Changing it

- **Class times, row sizes and the exit row:** on the Settings page.
- **The other numbers** are at the top of `parking.py`: `EARLY` (what counts as leaving early),
  `MIN_ENTRIES` (when the report stops warning) and `MIN_TO_LEARN` (how many real leaving times it needs
  before it trusts them more than the timetable).

## What it gets wrong

- **Suraj has not used it at the gate yet.** That needs the college's permission, which I do not have.
  So nothing here proves that it reduces blocked bikes. A small trial would be the next step.
- **Row sizes are estimates by eye**, not a count of real bikes.
- **Where the exit and the rows are is assumed**, not checked: the exit is level with row B, row D is
  next to it and row E is at the far end. The exit row and row sizes can be changed on the Settings page.
- Entry and exit are the same gate. The tool plans where bikes park, not the crowd at the gate.
- It only knows about bikes that were given a spot. If many were not, the empty spots are wrong.
- A bike that leaves without "Bike out" keeps its spot until midnight.
- It cannot tell which exact bike is blocking which.
- **Nearest the exit may not mean easiest to leave.** In a survey at another college, people who
  parked at the front had more trouble getting out (see `research.md`). My entries agree: people near
  the exit moved 3.7 bikes on average, and people inside moved 2.7. The report warns about this.
- The spots have no numbers painted on them, so riders must count or follow the colours.
- Equal parts are a guess. Departments do not have equal numbers of bikes.
- Riders' replies are from memory, not measured.
- It cannot make anyone park where it says.

## Video

[Watch the 3-minute video](https://www.loom.com/share/cfea4524013b4c2ca710b4f04c875dce)
