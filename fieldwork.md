# Fieldwork

## The place

Two-wheeler parking, PES University, Bangalore.

- Date and time I was there: 23 December 2026, about 5:30 PM. I stayed about 1 to 2 hours.
- Where I stood: near the bike parking, watching how students moved their bikes in and out.

## Photo 1

![Bike parking at PES University](photos/parking-1.jpg)

- Taken on: 23 December 2026, about 5:30 PM
- Which floor: first floor
- What it shows: an open parking area in front of a covered one, both with many bikes.
  In the open area bikes face different ways, and I can see no painted spots there.
- Classes end by 4 PM, but many bikes are still here at 5:30 PM. So people do not always leave
  when their classes end.
- Number plates are blurred on purpose.

## Photo 2

![Inside the covered parking](photos/parking-2.jpg)

- Taken on: 23 December 2026, about 5:30 PM
- Which floor: ground floor
- What it shows: inside the covered parking. Yellow lines mark a lane down the middle, and
  white lines divide the spots on both sides. No spot numbers can be seen. There are bikes
  along both walls and in the middle, and many spots near the camera are empty.
- The photo is blurred because the phone moved.

Both photos are from about the same time. The first floor was packed, while this part of the ground
floor had many empty spots. So the problem is not only a lack of space.

## Conversation

- Name: Suraj
- Role: parking guard
- Date: 22 December 2026, 5 PM

Three things Suraj said:

1. There is no order in the parking. People from every department park anywhere.
2. It is very chaotic when students take their bikes out.
3. Students always argue with each other at that time, because their bikes are stuck.

One thing that surprised me: until now, nobody has built any system to manage this.

What it changed in my plan: there is no order today, so the tool has to create one. Every bike
gets a place, and the bikes that leave first get the spots nearest the exit. The gate sign tells
everyone this before the morning rush.

On 23 December I also corrected the plan:

- Space for 440 bikes, not 600 (two floors of 220 each).
- Class ending times were fixed, and Psychology was added.
- Entry and exit are the same gate, so both floors count as equally near.

## What other riders told me

On 23 December 2026 I asked 20 friends: 4 each from BTech, BCA and Law, 3 each from Design and
Psychology, and 2 from BBA. Their names are left out because this repo is public.

First I asked in general. They said:

- In the morning there is no order in the parking. Anyone parks anywhere, in whatever place is left.
- When they leave early, their bike is far inside. They guessed 2 or 3 bikes to move, and 10 to 15
  minutes to get out.
- One friend from Law gets stuck at 4 PM, because people who stay in college after class have not
  taken their bikes yet.

Then I asked each of them about their own trip that day. Those are the 20 rows in `data.csv`.

## What I know as a student here

- I have faced this problem myself. Sometimes I reach college early, at 7:20 AM, so I have to park
  inside. People who come after 7:20 park in front of me. I also leave early, so my bike gets stuck.
- So the order people arrive in matters too. Someone who comes early and leaves early has it worst.
- Classes start at 8 AM for every department, but end at different times. So most bikes
  should arrive around the same time and leave in groups.

## Data

- How I collected it: I asked each rider about their trip on 23 December and wrote it on paper. It was
  typed in from my page. All 20 rows are marked `rider`. They are from memory. I did not measure them.
- Number of entries: 20
- What they show:
  - 14 of 20 had to move bikes. The average was 3.4 bikes and 11 minutes of waiting.
  - The 10 who left before 3 PM moved 5.6 bikes on average. The 10 who left later moved 1.1.
  - Nobody from Law moved a bike that day, although one of them told me it does happen.
  - Parking near the exit did not help: 3.7 bikes moved on average, against 2.7 for people inside.
- What is missing or doubtful:
  - It is one day and only my friends, so it is a small and uneven sample.
  - In 12 rows the waiting time is longer than the gap between planned and actual leaving. This is
    possible, because riders can go to their bike earlier than they planned. For example, the rider in
    row 15 planned to leave at 2:30, was at the bike by about 2:15, waited 14 minutes and was out at 2:30.
    I worked this out for all 19 rows with a waiting time, counting "left" as out of the parking. In 18
    of them the rider reached the bike after class ended. Row 2 is off by 5 minutes.
  - Row 14 has no waiting time and row 2's parking time was hard to read on my paper.
  - Row sizes are estimates by eye. The order of the rows and the exit position are assumed.
  - The tool draws both floors the same, but part of the first floor is open and has no painted spots
    that I can see.
  - Neither photo clearly shows a blocked bike.
  - Suraj has not used the tool or the gate sign. That needs the college's permission first.
