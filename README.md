# Jarvis Desk

An interactive desk surface. A projector draws onto the desk, an overhead webcam
tracks where your hand is and recognises marker-tagged objects, and an Arduino
handles four buttons and a knob.

Put a mug on the desk and a ring appears around it. Wave your hand over the desk
and a ball of light bounces away from it. Press a button and the desk shows a clock,
a timer or a stopwatch.

Built over 12 weeks as a FocusedAI internship project, in seven sprints.

---

## Status

| Sprint | Weeks | Focus | Status |
| --- | --- | --- | --- |
| [0 — Setup and plan](wiki/sprint-0.html) | 1 | Tools installed, plan made, parts ordered | Done |
| [1 — Buttons and screen](wiki/sprint-1.html) | 2–3 | Buttons and knob drive a live projector screen | Paused (mounting and wiring later) |
| [2 — Hand sensor](wiki/sprint-2.html) | 4–5 | The webcam and MediaPipe show where a hand is | Done |
| [3 — Camera and calibration](wiki/sprint-3.html) | 6–7 | Camera finds the objects on the desk (no markers), lined up with the projection | In progress |
| [4 — Physics loop](wiki/sprint-4.html) | 8–9 | Balls bounce off hands and objects | In progress |
| [5 — Polish and proof](wiki/sprint-5.html) | 10–11 | Stable, documented, tested | Not started |
| [6 — Showcase](wiki/sprint-6.html) | 12 | Presentation and reflection | Not started |

Started 9 October 2026. Every file is explained in the [code tour](wiki/code-tour.html), and each sprint has a review in `docs/sprint-reviews/`.

**Sprints 1 to 3 are the minimum viable product.** Sprint 4 is a stretch goal. If time
runs short, cut stretch goals first — never the sprint demo or the docs.

**Rule for the team:** if a sprint's demo does not pass, do not start the next sprint.
Fix the gap first.

---

## Repository layout

```
bridge/jarvis_bridge.py      Arduino -> browser bridge, and the web server
bridge/projector.py          cast to the projector, page full screen on it
bridge/cast_click.ps1        clicks the projector in the Windows Cast panel
bridge/hand_tracker.py       the hand sensor: webcam + MediaPipe (Sprint 2)
bridge/object_tracker.py     the object sensor: background subtraction (Sprint 3)
bridge/replay_clip.py        play a recorded camera clip back through the object sensor
bridge/camera.py             finds the webcam by name (the Logitech C270)
bridge/desk_geometry.py      camera pixels -> desk coordinates, and the steadying
bridge/calibrate_desk.py     click the four corners of the projection, once
bridge/models/               the MediaPipe model file lives here (not in git)
jarvis_desk/jarvis_desk.ino  Uno sketch: 4 buttons, knob, buzzer
web/index.html               the page the projector shows
web/physics.js               the balls: bouncing off edges, objects and each other (Sprint 4)
calibration.json             written by calibrate_desk.py (not in git)
tests/test_bridge.py         22 tests, no hardware needed
tests/test_projector.py      16 tests, no projector needed
tests/test_desk_geometry.py  24 tests, no camera needed
tests/test_hand_tracker.py   18 tests, no camera and no model needed
tests/test_camera.py          7 tests, no camera needed
tests/test_object_tracker.py 91 tests, no camera needed (painted frames)
tests/test_desk_objects.py   31 tests, the Desk screen's plumbing, no camera needed
tests/test_physics.js        25 tests for web/physics.js, run with Node (no packages)
requirements.txt

wiki/index.html              wiki home, open this first
wiki/wiki.css                shared styling for every wiki page
wiki/sprint-0.html ... -6    one wiki page per sprint
index.html                   redirect to wiki/index.html, nothing else
```

Two files are named `index.html` and they are unrelated: `web/index.html` is the
live desk page the projector shows, `wiki/index.html` is the sprint wiki home.

The project also carries four small files that are easy to mistake for clutter:

| File | What it is for |
| --- | --- |
| `.gitignore` | Keeps `__pycache__/` and the kiosk browser profile out of the repo |
| `.gitattributes` | Normalises line endings — `.ino` as LF, `.ps1` as CRLF. Do not delete it: the wiki pages contain `–` and `·` and this is part of what keeps them intact |
| `.vscode/settings.json` | Pins the Live Server port to 5501 so everyone previews the wiki on the same URL |
| `LICENSE` | The project licence |

`__pycache__/` folders are Python's compiled bytecode cache. They are generated
every time the bridge or the tests run, are already ignored by git, and can be
deleted at any time — Python rebuilds them on the next run.

Arriving in later sprints: `docs/` for the Build Guide and the sprint reviews.

---

## Running the desk

Needs **Python 3.10 or newer**. Run everything from the project root.

```bash
python -m pip install -r requirements.txt
python bridge/jarvis_bridge.py
```

That starts the bridge, casts to the projector, opens the desk page full screen
on it and turns on the hand sensor with the C270 webcam. The page is also at <http://localhost:8000> if you want it in a normal tab.
`Ctrl+C` stops the bridge and closes the full-screen window.

| Command | What it does |
| --- | --- |
| `python bridge/jarvis_bridge.py` | Find the Arduino, cast to the projector, show the page, track your hand |
| `python bridge/jarvis_bridge.py --no-serial` | No hardware — drive the screens from the keyboard |
| `python bridge/jarvis_bridge.py --no-cast` | Skip the projector, plain browser tab on this screen |
| `python bridge/jarvis_bridge.py --list-ports` | Show which serial ports exist |
| `python bridge/jarvis_bridge.py --port COM3` | Skip auto-detection and use this port |
| `python bridge/jarvis_bridge.py --http-port 8080` | Serve on a different port |
| `python bridge/jarvis_bridge.py --no-browser` | Open nothing — no cast, no tab |
| `python bridge/jarvis_bridge.py -v` | Log every line coming off the Arduino |
| `python bridge/jarvis_bridge.py --no-camera` | Hand sensor off — buttons and screens only, starts faster |
| `python bridge/jarvis_bridge.py --camera 1` | Use a different camera, by number or by part of its name |
| `python bridge/jarvis_bridge.py --smoothing 0.2` | Steadier hand dot, a little more lag |

The hand sensor is **on by default**, but it never stops the desk: if the camera, the
MediaPipe model or `calibration.json` is missing, the clock and timer still work and
the bridge prints what to fix. The old `--desk` option still works and does nothing
extra. Check the top right of the page for "Arduino connected".

### The projector

The projector is a Miracast dongle — the one on this desk calls itself
`Hccast-5B8F5D_mira`. `bridge/projector.py` does three things at startup:

1. **Casts to it.** There is no command line for "connect to a wireless display", so
   it presses `Win+K` and clicks the dongle in the Cast panel through UI Automation.
   If the dongle is already connected, or plugged in over HDMI, this step is skipped.
2. **Extends.** The projector becomes a second screen, so the desk page gets it to
   itself and you keep the laptop panel for the terminal.
3. **Opens the page full screen on it** — Chrome or Edge in kiosk mode, positioned on
   the projector's screen. No tabs, no address bar.

| Command | What it does |
| --- | --- |
| `--list-cast-devices` | Print the wireless displays this PC knows, and every screen |
| `--cast-test` | Try the cast on its own and print what the Cast panel showed |
| `--cast-debug` | Same dump, but while the bridge runs normally |
| `--cast-device mira` | Match a different dongle by part of its name |
| `--cast-mode duplicate` | Mirror both screens instead of extending (`keep` leaves Windows alone) |
| `--cast-timeout 60` | Wait longer for the projector screen to appear |
| `--no-cast` | Do not cast at all |

The cast is best-effort: if clicking the dongle does not work, the bridge tells you to
press `Win+K` and pick it yourself, and keeps waiting for up to `--cast-timeout`
seconds. **It never stops the bridge** — the page is being served the whole time.

First run with a new dongle: pair it once by hand (`Win+K`, pick it). Windows
remembers it after that, and `--list-cast-devices` will show it.

### How it fits together

```
4 buttons + knob -> Arduino Uno -> USB serial ---> jarvis_bridge.py -> web/index.html
overhead C270 webcam -> hand_tracker.py (MediaPipe) --^
                         + object_tracker.py (Desk screen only)
```

The sketch prints lines like `BTN 2` and `KNOB 30`. The bridge reads them on a
background thread, the hand tracker adds the hand's desk position on another, and both
are pushed to every open browser tab as Server-Sent Events. While the page shows the
Desk screen, the same camera loop also looks for objects and sends their outlines. The bridge also serves
`web/` over HTTP on 127.0.0.1.

### Tests

```bash
python -m pytest tests   # 209 tests, ends with "209 passed"
```

`pytest` is in `requirements.txt`. Use it rather than `unittest discover`, which
silently skips the tests in `test_camera.py`.

No hardware needed, so run them after any change to the bridge.

The ball physics has its own tests, in JavaScript. They need Node.js and nothing else:

```bash
node tests/test_physics.js   # ends with "25 tests pass"
```

Run them after any change to `web/physics.js`.

### Keys on the desk page

| Key | Does |
| --- | --- |
| `1` – `4` | Stand in for the four buttons: move between Home, Timer, Stopwatch and Desk, and speak the time |
| `c` | On Desk: photograph the empty desk again (same as button 3) |
| `h` | Let the mouse stand in for a hand, to check the dot with no camera (Sprint 2) — on Desk it pushes balls too |
| `b` | On Desk: add a ball (same as button 2) |
| `x` | On Desk: clear all the balls |
| `v` | Open or close the camera view: what the webcam sees and what the object sensor made of it |
| `m` | In the camera view: switch between the camera picture and the mask |
| `r` | In the camera view: record 8 seconds of camera frames to `recordings/`, for tuning |
| Click | On Desk: click an object to name it |
| `?` | Show or hide a card listing these keys. It shows by itself when the bridge runs with `--no-cast` (laptop testing), and never on the projector unless you press it |

---

## Hardware

| Part | Notes |
| --- | --- |
| Arduino Uno | 4 buttons on pins 2 to 5 (`INPUT_PULLUP`), knob on A0, buzzer on pin 8 |
| Webcam: Logitech C270 | Above the desk, pointing down, whole projection rectangle in view. Tracks hands, and from Sprint 3 the objects on the desk. Found by name, so its camera number does not matter |
| Projector | Focus locked, keystone correction **off** |

The hand sensor started as a grid of IR beams and was switched to the webcam in
Sprint 2 — no extra electronics, and the same camera does the objects later.

---

## The sprint wiki

**Open [`wiki/index.html`](wiki/index.html) in a browser.** That is the home page, and
every sprint page links back to it and across to the others. Opening the `index.html`
at the project root works too — it just forwards you there.

Every sprint page has the same four sections:

1. **What I did** — the goal, the demo, the user stories, and a day-by-day table of
   steps with a "Done when" for each.
2. **Test cases** — each one something you can run and get a clear pass or fail from.
3. **Expected outcome** — what should work by the end, plus the demo checklist and the
   definition of done.
4. **What actually happened** — written *after* testing: what worked, what broke, what
   took longer than expected.

Sections 1 to 3 are filled in from the project plan. Section 4 is yours to write as
you go, and it is the part that matters most at the showcase.

### Keeping it current

- Tick a checklist item by adding `class="done"` to its `<li>`.
- Mark a step or test done by changing `class="status todo"` to `class="status done"`,
  and the cell text to `Done` or `Pass`.
- Update a sprint's status in **two** places: the `Status` field on the sprint page and
  the table on `wiki/index.html`.
- All styling lives in `wiki/wiki.css` — change it once and every page follows.
- Save these files as **UTF-8**. They contain `–` and `·`; an editor that saves as ANSI
  will turn those into `â€“` and `Â·` across every page.

---

## How each sprint runs

1. **Plan** (day 1, 30 min) — pick the tasks, put them in TO DO, agree the demo date.
2. **Build** (days 2–8) — stand-up at the start of each session, move cards as they
   progress, ask for help early.
3. **Demo** (day 9 or 10) — run the demo checklist. Failures become cards in the next
   sprint's TO DO.
4. **Reflect** (last session, 20 min) — what went well, what did not, what changes.

Write the review in `docs/sprint-reviews/S<number>.md`:

```
# Sprint S<number> review
Goal:
Demo result: pass / partial / fail
What went well:
What did not go well:
Changes for next sprint:
Time planned vs. used:
```

The board has five columns, plus a Risks column added in Sprint 0:

```
BACKLOG | TO DO (this sprint) | DOING | TESTING | DONE
```

---

## Safety

- Everything runs at low voltage (5 V and 3.3 V). Never wire the desk to mains.
- The overhead camera sees whatever is on the desk, and whoever is leaning over it.
  Say so before you record anything, and do not leave it running unattended.
- Hand tracking happens entirely on this machine. No picture and no video ever leaves
  it, and nothing is written to disk — only the hand position is sent to the page.
  Say that too, because people ask.

---

## The hand sensor (Sprint 2)

The desk knows where your hand is from the overhead webcam, not from any extra
hardware. MediaPipe finds the hand in each frame, three palm landmarks are averaged
into one point, and a homography turns that camera pixel into a **desk coordinate**:
two numbers from 0 to 1 across the projection, `(0,0)` at the top left. Every part of
the project that draws on the desk works in those numbers and never in camera pixels.

Set it up once, in this order:

```bash
python -m pip install -r requirements.txt
```

Then fetch the MediaPipe model, which pip does not install (about 7.8 MB, once):

```bash
python bridge/hand_tracker.py --where-is-the-model
```

That prints the one command that downloads it into `bridge/models/`. Finally, with the
projector on and showing the page, tell the camera where the projection is:

```bash
python bridge/calibrate_desk.py
```

Click the four corners of the **projected page, clockwise from its top left** — go by
the page as you read it standing at the desk, not by where the corners sit in the
camera picture. The camera may see the desk from another side or mirrored, so touch
each corner with a finger and click where the finger shows up. Check the white grid it
draws sits square on the page, and press `s`. That writes `calibration.json`. Now run
the bridge as normal and the dot follows your hand.

| Command | What it does |
| --- | --- |
| `python bridge/camera.py` | List every camera Windows sees, and which one is the C270 |
| `python bridge/calibrate_desk.py` | Click the four corners, save `calibration.json` |
| `python bridge/calibrate_desk.py --check` | Print the saved calibration, no camera needed |
| `python bridge/hand_tracker.py --preview` | Camera window with your palm marked — the quickest "is it seeing me?" |
| `python bridge/hand_tracker.py --print` | Print desk coordinates, no window |
| `python bridge/hand_tracker.py --where-is-the-model` | How to fetch the model file |

The camera and the projector have to stay exactly where they were when you calibrated.
Nothing in the software can tell that they moved — the dot just lands in the wrong
place. Mark both with tape and re-run the calibration after any knock.

With no camera at all, press `h` on the desk page: the mouse stands in for a hand, so
the dot can be checked without any of this.

---

## The object sensor (Sprint 3)

The plan put a printed marker on every object. This build does not: it finds objects
by **background subtraction**, so anything put on the desk is found and gets its real
outline. The cost is that the desk does not know *what* a thing is, only that it is
there — names are a later step.

How it works: the camera photographs the **empty desk** once. After that, every frame
is compared with that photo, and whatever is different is a possible object. The hand
is cut out using the landmarks MediaPipe already finds, anything touching the edge of
the picture is ignored (an arm always comes in from the edge), and a blob has to sit
still for half a second before it counts. Each object gets a number and keeps it
while it is slid around — and gets the same number back if it is picked up and put
down somewhere else within 15 seconds (matched by size and colour).

Shadows are not objects. A shadow only dims the desk: the colour and the grain of the
surface stay the same underneath. An object replaces the surface, so its grain changes —
which is also how a dark object on a dark desk is still found when a shadow falls on it.

### On the desk page: the Desk screen

Button 1 now cycles **Home → Timer → Stopwatch → Desk**. Desk is a dark, nearly empty
screen with a green outline and a number round every object, and the hand dot on top.

- Opening Desk photographs the empty desk after one second (time to get your hand
  back from the button), so keep it clear when you switch to it. The screen says so.
- Button **3** (or `c`) on Desk means "clear desk": photograph it empty again.
- Leaving Desk switches object tracking off, so the clock, timer and stopwatch run
  exactly as before. On Desk the camera looks for objects on every frame as well as
  the hand; that is cheap (a half-size picture, about 10 ms), but if the dot ever feels
  sluggish there, raise `OBJECT_EVERY_N_FRAMES` in `bridge/hand_tracker.py`.
- A timer that finishes while Desk is showing jumps to the Timer screen as usual.

- **Naming objects.** Click an object on Desk and type a name; Enter saves, an
  empty name forgets it, Esc cancels. Named objects are drawn green with their
  name; objects with no name are amber with their number. Names are saved in
  `objects.json` (project root) with the object's size and colour, so a mug is
  still "Mug" after it is picked up and put down, or after a restart. You can
  edit or delete names in that file by hand. Size is measured against the desk,
  but only roughly: re-name things after the camera moves a lot. The code is
  `bridge/object_names.py`.

Why only on Desk: the camera compares the desk with a photo of it, and on the other
screens the projected clock and timer change every second, which would look like
objects. Desk keeps the projection still. **With the projector on, this still needs
work** — the green outlines are projected light landing next to the object, and the
camera will see that too. Until that is solved, test Desk with the page on the laptop
screen and the camera pointing at the desk.

### Balls (Sprint 4, so far)

On the Desk screen, button **2** or `b` adds a ball of light, up to 20. Balls bounce
off the edges of the desk, off each other, and off the outline of every object the
camera has found — the real outline, so a ball glances off the slanted side of a remote.
They move only while Desk is showing, and wait where they are on the other screens.

The maths is all in `web/physics.js`, which never draws anything, so it can be tested
with Node. The knobs are at the top of that file: ball size, how much speed a bounce
keeps off an edge, an object and another ball, friction, launch speed. Log every change
and why (Sprint 4, day 5).

**Moving objects push balls.** The bridge sends each object's speed along with its
outline, and a ball hit by a moving object takes on its speed — slide a mug into a ball
and it shoots off ahead. Between camera updates the page keeps sliding the outline along
at that speed (plus a little extra for the camera's own delay, `OBJECT_PREDICT` in
`web/index.html`), so the outline and the hitbox keep up with the mug instead of
trailing behind it. If a fast object lands right over a ball between two updates, the
ball is pushed out of the front, the way the object is going.

**Hands push balls too.** The bridge sends the hand's outline with every hand update —
the shape round all 21 landmarks, padded out to the edges of the fingers
(`HAND_OUTLINE_PADDING` in `bridge/hand_tracker.py`). On Desk it is drawn faintly in
blue, and balls bounce off it like any object: a sweep of the hand knocks a ball across
the desk, and a hand held still is a wall. The page works out the hand's speed from one
update to the next. The `h` mouse hand gets a round outline, so this works with no
camera at all.

Not yet: picking a ball up by hovering over it.

### On its own, for tuning

The object sensor also runs with the **camera only** — no bridge, no projector:

```bash
python bridge/object_tracker.py --preview
```

Start it with the desk clear; it photographs the empty desk in the first two seconds.

| Key | What it does |
| --- | --- |
| `c` | Photograph the empty desk again (clear the desk first) |
| `m` | Show the black-and-white mask instead of the camera picture — the best view for tuning |
| `q` | Quit |

`python bridge/object_tracker.py --print` does the same with no window and prints a
line each time an object appears or goes.

Close the bridge first: only one program can use the webcam at a time.

The knobs are at the top of `bridge/object_tracker.py`, each with a comment. The two
that matter most are `DIFF_THRESHOLD` (bits of desk showing up as objects: raise it;
pale objects missed: lower it) and `MIN_AREA` (the smallest thing that counts). If a
shadow still shows up as an object, lower `SHADOW_DARKEST`; if a dark object still
goes missing under a shadow, lower `TEXTURE_TOLERANCE` a little.

### Seeing what it sees: the camera view

Press `v` on the desk page (any screen) for a live panel of the webcam picture with
the object sensor's decisions drawn on it:

| On the picture | Means |
| --- | --- |
| Green outline, `#number`, arrow | An object it is tracking; the arrow shows where it is heading |
| Red outline and a reason | A blob it threw away: `touches the edge`, `too small`, `too thin` or `off the desk` |
| Orange shading | The hand and the arm strip, cut out on purpose |
| White box | The edge of the projection, from the calibration |
| Bar along the top | How many objects, how much of the picture differs from the empty desk (50% means "everything changed"), and the light correction (below) |

`m` switches the panel to the mask: white is "not the empty desk". When an object
goes missing, the mask shows whether the camera saw it at all, and the red reasons
show why it was thrown away. The pictures are only made while the panel is open, so
it costs nothing otherwise. Use it on the laptop, not the projector: projected onto
the desk, the camera would be looking at its own picture.

The same picture is what `python bridge/object_tracker.py --preview` shows, when the
bridge is not running.

### The webcam's own adjustments

The C270 keeps re-choosing its exposure and colour balance. When an arm or a dark
object comes into view, it can brighten the whole picture by a third — and compared
with the empty-desk photo, that used to be "everything changed", which also stopped
all tracking until `3` was pressed. Now each frame is first scaled back to the empty
desk's brightness and colour: the typical change across the whole picture is the
camera's doing, because objects and hands never cover most of it. The camera view's
`light x1.24` shows the correction at work. `EXPOSURE_COMPENSATION` and
`MAX_EXPOSURE_GAIN` in `bridge/object_tracker.py` control it.

The same goes for the **grain** of the surface, and on carpet it mattered most. The
empty-desk photo averages 30 frames, which smooths the camera's noise away, so every
live frame is grainier than the photo — about 1.2 times on this desk with nothing going
on, and about 1.55 times once a hand comes in and the camera darkens itself and turns
its gain up. That made 30 to 40% of the carpet light up red in the camera view, merged
patches of carpet into objects, and spoilt their outlines. Now the typical change in
grain across the picture is divided out as well (`TEXTURE_COMPENSATION`, shown as
`grain x1.55`), and only places whose texture changed differently from everywhere else
count. On the recorded clip that took the changed area with a hand in view from about
40% to about 1%.

### Recording a clip for tuning

With the camera view open, `r` saves the next 8 seconds of raw camera frames — no
drawings on them — into `recordings/<date and time>/`, with where MediaPipe saw the
hand in each frame and the object sensor's photo of the empty desk. That is enough to
replay the exact same moment through the sensor away from the desk, to tune it on real
pictures. Open Desk first (so the empty-desk photo exists), press `v`, then `r`, and do
whatever is going wrong. `recordings/` is ignored by git.

To play a clip back through the sensor — after changing a setting, say — use:

```bash
python bridge/replay_clip.py recordings/2026-11-20_19-30-14
```

It shows the same picture as the camera view, frame by frame (space pauses, `.` steps
while paused, `m` for the mask, `q` quits). `--print` prints a line per frame instead,
and `--save FOLDER` writes the annotated frames to a folder.

Things it cannot know:

- Anything on the desk when the empty-desk photo is taken becomes part of "empty".
  Take it away afterwards and its *gap* shows up as an object. Press `c`.
- If the camera is knocked, or the room's lights are switched on or off, the whole
  picture changes and the camera view says so. Press `3` (or `c`).
- An object that pokes out of the camera's view is ignored, like an arm.

**Held and carried objects.** The hand is cut out of the picture, and so is a strip
running from the wrist out towards the arm, about as wide as a forearm. Without that,
an object in your hand joins up with your arm, the arm runs off the edge of the picture,
and the object is thrown away with it. While you hold something, its outline is only
the part your fingers are not covering. An object that went away and comes back within
3 seconds — picked up and put down, or carried — gets its number back straight away,
even while it is still moving. Brand-new objects still have to sit still for half a
second first. The strip's width is `ARM_WIDTH` in `bridge/object_tracker.py`.

**Objects hidden in the hand.** A small object picked up right into the hand cannot be
seen at all — the camera only sees the back of the hand. So an object that disappears
under a hand is assumed to be *in* it, and moves with the hand. Put it down anywhere and
it is recognised by its size and colour and gets its number back. (Passing a hand over
an object and moving on works the same way: when the object shows again where it was,
it is matched back.)

**Held objects show only what can be seen.** While fingers cover part of an object, its
outline is just the part peeking out, where it actually is — even a scrap too small to
be an object on its own counts, as long as it is next to the hand and belongs to an
object already being followed (`SCRAP_AREA`). When the object is completely hidden in
the hand, nothing is drawn or sent to the balls: the hand is a collider itself, so it
stands in for the object. The camera view shows a grey "#2 in hand" label instead, and
the tracker keeps following it with the palm — the wrist and knuckles, which stay put
while the fingers curl — so it gets its number back when it is put down. (An earlier
version guessed at the hidden part by keeping the whole outline and sliding it along;
it drifted away from the real object and could not know when the object turned.) A hand
counts as "near" within one hand-padding of the object (`NEAR_HAND`), because the
visible part of a held object sits just outside the fingers.

**Speed.** Objects are looked for in a half-size copy of each frame (`WORK_WIDTH`),
about four times quicker than full size and quick enough to follow a slid mug. Each
object's speed is smoothed over a few frames so camera jitter does not count as
movement (`VELOCITY_SMOOTHING`, `STILL_SPEED`).

Not done yet: coping with the projection itself changing what the camera sees.

---

## A camera that moves (the arm) — test mode

The camera is going on an arm that can move while the desk is in use, and the
projector stays put. A calibration clicked once (`calibration.json`) and a
photo of the empty desk both go stale the moment the camera moves. So there is
a second way to run the camera:

    python bridge/jarvis_bridge.py --moving-camera

- **The Desk screen projects four white corner dots** inside thin brackets. The
  top-left dot has one small dot beside it and the top-right has two, so the
  corners can be told apart from any angle. The top bar and the legend hide on
  Desk so the dots are clear, and so their changing text is not taken for objects.
- **Every frame, the bridge finds the dots** (`bridge/desk_marks.py`) and works
  out a fresh homography, so the hand dot stays right while the camera moves.
  No `calibration.json` is needed.
- **Objects are found in a straightened picture**: each frame is warped onto the
  desk as if seen from straight above, and the background subtraction works
  there. The empty desk looks the same in that picture wherever the camera is.
  Parts of the desk out of the camera's view count as "no change", and an object
  cut off by the edge of the view waits until it is wholly in sight.
- **What the page projects is ignored**: the dots, the ring round each outline,
  each label, the balls and the toast (the page sends where its balls are with
  `POST /drawn`).
- If the dots go missing (a hand over a corner), the last homography is kept
  for half a second, then tracking pauses until they are back.
- The camera view (`v`) shows the camera with the dots it found and the edge of
  the projection on the left, and the straightened desk with the objects on the right.
- `r` recordings save each frame's homography, so `bridge/replay_clip.py`
  replays a moving-camera clip the same way.

Known limits: tall objects lean differently from different angles, so their
outline smears while the camera moves; the camera has to see all four corner
dots; and a very fast move blurs the dots. On its own, `python bridge/desk_marks.py --preview`
shows just the dot finding.

---

## Troubleshooting

| Problem | Cause and fix |
| --- | --- |
| `Could not use COM3` | The Arduino Serial Monitor is open and holding the port. Close it, then start the bridge. |
| Buttons register twice per press | Debounce. Raise `DEBOUNCE_MS` in the sketch (default 30 ms). |
| A dot appears with nobody at the desk | Something hand-shaped in view, or harsh light. Check with `hand_tracker.py --preview`, then even out the lighting. |
| Rings land next to objects, not on them | The camera or projector moved. Mark their positions with tape and re-run calibration. |
| Balls freeze during a demo | The browser pauses animation for hidden windows. Keep the desk page in front and full screen. |
| `No wireless display matching 'mira'` | The dongle has never been paired, or it is off. Switch it on, press `Win+K`, pick it once. |
| The cast panel opens but nothing is clicked | UI Automation missed the dongle. Click it yourself — the bridge is still waiting — then run `--cast-test` and read the dump it prints, or `%TEMP%\jarvis-cast-dump.txt`, to see what the panel actually called it. |
| The page opens full screen on the laptop, not the projector | Windows had not finished adding the second screen. `Ctrl+C` and start the bridge again, or raise `--cast-timeout`. |
| A full-screen page is stuck on the projector | Kiosk mode has no close button. `Alt+F4`, or `Ctrl+C` the bridge — it closes the window on the way out. |
| `The desk is not calibrated yet` | Run `python bridge/calibrate_desk.py` with the projector on. |
| `MediaPipe's hand model is missing` | Run `python bridge/hand_tracker.py --where-is-the-model` and then the command it prints. |
| The calibration window says "No Signal" | That is the Elgato capture card, not the webcam. The scripts pick the C270 by name — if you passed `--camera 0`, drop it. |
| `No camera with "C270" in its name` | The webcam is unplugged, or Windows calls it something else. `python bridge/camera.py` lists what it can see. |
| `Cannot look up a camera called "C270"` | `pygrabber` is missing. `python -m pip install -r requirements.txt`, or pass a number: `--camera 1`. |
| `Cannot open C270 (camera 1)` | Something else has the webcam — Teams, Zoom, the Camera app. Close it and start the bridge again. |
| `Hand sensor off: it needs OpenCV and MediaPipe` | `python -m pip install -r requirements.txt`, or start with `--no-camera` if you do not want the hand dot. |
| The dot moves left when your hand moves right | The corners were clicked by the camera picture, which is mirrored. Re-run `calibrate_desk.py` and click by the projected page. |
| The dot is there but in the wrong place | The camera or projector moved since calibration. Re-run `calibrate_desk.py`. |
| The dot lags behind your hand | `--smoothing` is too low. Raise it towards 1.0. |
| The dot shivers when your hand is still | `--smoothing` is too high. Lower it towards 0.05. |
| No dot, and the preview says "hand, but off the desk" | The camera sees your hand but the homography puts it outside the projection — usually a corner clicked in the wrong order. Re-calibrate clockwise from the page's top left. |

---

## Done definition for the whole project

- Every sprint demo checklist has passed at least once.
- The Sprint 5 "new person" test passed — someone who did not build it got it running
  from the docs alone.
- Both test suites pass.
- The Build Guide, README and wiki match the code.
- The showcase has been given and the reflection is saved.
