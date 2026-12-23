# PES bike parking

A tool for **Suraj, the parking guard at PES University, Bangalore**. Bikes get
blocked because people who leave late park in the way of people who leave early.
The tool gives each bike a row based on when it will leave, and lets a blocked
student call Suraj from their phone.

I spoke to Suraj on 22 December 2026 at 5 PM. Suraj said there is no order in the parking,
people from every department park anywhere, and it is very chaotic when bikes are taken out.
The tool creates an order: the bikes that leave first get the rows nearest the exit.

## Run it

Needs Python 3 and nothing else.

On Windows, double-click `start.bat`. It opens Suraj's page in the browser. Or type:

    python parking.py          prints the answer from data.csv
    python app.py              the website, on this computer only
    python app.py --share      the website, for phones on the same Wi-Fi
    python test_parking.py     runs the tests

`app.py` prints the student address, Suraj's address and Suraj's PIN. The PIN is
in `pin.txt`, which must not go on Git. Change it by editing that file.

## How a day works

1. A student opens the site, taps their department and gets a ticket and a row.
   If they have no phone, Suraj does it on the Gate page.
2. If their bike is blocked, they tap "Call Suraj to my bike". It shows at the
   top of Suraj's page within about 5 seconds, with the row.
3. Suraj frees the bike and taps "Bike is free now". The wait is measured.
4. When leaving, the student enters how many bikes were moved and taps "I have left".

## How it picks a row

1. Take the leaving time. If blank, use the department's usual one: the middle
   real leaving time in `data.csv` once there are 3, otherwise the timetable.
2. Cut the 440 spaces into equal parts, one per different leaving time. The
   earliest leavers get the part nearest the exit. There are 2 floors, each with
   3 horizontal rows of about 60 bikes and 2 vertical rows of 20. Both floors are
   equally near the gate, so the near rows of both are used first.
3. Use the first row with space there, moving away from the exit. If those are
   full, come back towards the exit.

## Bad rows

A bad row in `data.csv` is skipped, and the line number and reason are shown. It
stays in the file so it can be fixed. Dates must look like 2026-12-23. Excel may
change them when saving, so edit the file in a text editor.

## Data

`data.csv` has one line per bike, with no names or number plates. Unknown answers are blank.
`gate` = logged live with this tool. `rider` = a rider told me about a dated trip.

The 20 entries were typed in from a handwritten notebook page. One waiting time (id 14)
could not be read, so it is blank.

How I collected it: TO WRITE

## Real output

What `python parking.py` prints for the 20 entries from 23 December 2026:

    Entries used: 20   Bad rows skipped: 0
    Had to move a bike: 14 of 20 who answered

    WHERE EACH DEPARTMENT SHOULD PARK (when empty)
      BTech       leaves 13:50  ->  G-H1   (from 4 real leaving times)
      BBA         leaves 14:00  ->  F1-H1   (timetable only)
      BCA         leaves 14:30  ->  F1-V1   (from 4 real leaving times)
      Design      leaves 15:35  ->  F1-H2   (from 3 real leaving times)
      Psychology  leaves 15:50  ->  G-V2   (from 3 real leaving times)
      Law         leaves 16:30  ->  G-H3   (from 4 real leaving times)

## What it gets wrong

- **Row sizes are estimates by eye**, not a count of real bikes.
- **The order of rows on each floor is assumed**, not checked. Fix it on the Settings page.
- Entry and exit are the same gate. The tool plans where bikes park, not the crowd at the gate.
- It only knows about bikes that checked in. If many do not, the free space is wrong.
- A student who forgets to tap "I have left" keeps the space until midnight.
- It cannot tell which exact bike is blocking which.
- Equal parts are a guess. Departments do not have equal numbers of bikes.
- Riders' replies are from memory, not measured.
- It cannot make anyone park where it says.

## Video

TO ADD: link to the 3-minute recording.
