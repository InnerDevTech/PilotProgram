/* Tests for web/physics.js. No browser and no packages needed - just Node:
 *
 *     node tests/test_physics.js
 *
 * Ends with "N tests pass", or lists what failed and exits with an error.
 */

"use strict";

var assert = require("assert");
var path = require("path");
var Physics = require(path.join(__dirname, "..", "web", "physics.js"));

var S = Physics.settings;
var ASPECT = 16 / 9;
var R = S.BALL_RADIUS;

/* ---- a tiny test runner ---- */

var tests = [];
function test(name, body) { tests.push({ name: name, body: body }); }

/* ---- helpers ---- */

// A world with one ball placed by hand, no randomness.
function worldWithBall(x, y, vx, vy, objects) {
  var world = new Physics.World(ASPECT);
  if (objects) { world.objects = objects; }
  world.balls.push({ id: 1, x: x, y: y, r: R, vx: vx, vy: vy, flash: 0 });
  return world;
}

// A square object, in world units, centred on (x, y).
function square(x, y, half) {
  return { id: 1, points: [[x - half, y - half], [x + half, y - half],
                           [x + half, y + half], [x - half, y + half]] };
}

function run(world, seconds, frame) {
  frame = frame || 1 / 60;
  for (var t = 0; t < seconds; t += frame) { world.step(frame); }
}

function speed(ball) { return Math.hypot(ball.vx, ball.vy); }

// Always returns the numbers given, in turn: makes addBall predictable.
function sequence(values) {
  var i = 0;
  return function () { return values[i++ % values.length]; };
}

function near(actual, expected, within, what) {
  assert.ok(Math.abs(actual - expected) <= within,
            (what || "value") + " was " + actual + ", expected " + expected + " +/- " + within);
}

/* ---- moving and walls ---- */

test("a ball in open space moves in a straight line", function () {
  var world = worldWithBall(0.5, 0.5, 0.2, 0.1);
  world.step(0.05);
  near(world.balls[0].x, 0.51, 0.001, "x");
  near(world.balls[0].y, 0.505, 0.001, "y");
});

test("a ball bounces off the left edge", function () {
  var world = worldWithBall(0.1, 0.5, -0.6, 0);
  run(world, 0.5);
  var ball = world.balls[0];
  assert.ok(ball.vx > 0, "should be heading right now");
  assert.ok(ball.x >= R, "should never be past the edge");
});

test("a ball bounces off all four edges and never leaves the desk", function () {
  var world = worldWithBall(0.8, 0.4, 0.7, 0.55);
  for (var t = 0; t < 20; t += 1 / 60) {
    world.step(1 / 60);
    var b = world.balls[0];
    assert.ok(b.x >= R - 1e-9 && b.x <= ASPECT - R + 1e-9, "x left the desk: " + b.x);
    assert.ok(b.y >= R - 1e-9 && b.y <= 1 - R + 1e-9, "y left the desk: " + b.y);
  }
});

test("hitting an edge loses some speed (WALL_BOUNCE)", function () {
  var world = worldWithBall(R + 0.001, 0.5, -0.5, 0);
  world.step(0.01);
  near(world.balls[0].vx, 0.5 * S.WALL_BOUNCE, 0.01, "vx after the bounce");
});

test("friction slows a ball down, and a slow ball stops", function () {
  var world = worldWithBall(0.9, 0.5, 0.02, 0);
  run(world, 1);
  assert.ok(speed(world.balls[0]) < 0.02, "should have slowed");
  run(world, 30);
  assert.strictEqual(speed(world.balls[0]), 0, "should have stopped");
});

/* ---- objects ---- */

test("a ball bounces straight back off the flat side of an object", function () {
  var world = worldWithBall(0.5, 0.5, 0.5, 0, [square(0.8, 0.5, 0.1)]);
  run(world, 0.8);
  var ball = world.balls[0];
  assert.ok(ball.vx < 0, "should be heading back left");
  near(ball.vy, 0, 1e-6, "vy");
  assert.ok(ball.x < 0.7 - R + 1e-6, "should not be inside the object");
});

test("a ball glances off a slanted edge like a mirror", function () {
  // A triangle whose long side slopes at 45 degrees and faces up-left.
  // A ball going right must come away going (mostly) up.
  var slope = { id: 1, points: [[0.6, 1.0], [1.2, 0.4], [1.2, 1.0]] };
  var world = worldWithBall(0.4, 0.65, 0.5, 0, [slope]);
  run(world, 1.4);
  var ball = world.balls[0];
  assert.ok(ball.vy < -0.3, "should be heading up after the 45 degree edge, vy " + ball.vy);
  // With a perfect mirror vx would be 0. OBJECT_BOUNCE < 1 only takes away
  // part of the speed into the edge, so a little rightward speed is left.
  var expectedVx = 0.5 * (1 - S.OBJECT_BOUNCE) / 2;
  near(ball.vx, expectedVx * Math.exp(-S.FRICTION * 1.4), 0.02, "vx");
});

test("a hit makes the ball flash, which then fades", function () {
  var world = worldWithBall(0.5, 0.5, 0.5, 0, [square(0.7, 0.5, 0.1)]);
  run(world, 0.25);
  assert.ok(world.balls[0].flash > 0.5, "should be flashing just after the hit");
  run(world, 1);
  assert.strictEqual(world.balls[0].flash, 0);
});

test("a very fast ball cannot pass through a thin object", function () {
  // A thin strip, about as thin as the camera ever reports (MIN_THICKNESS).
  var strip = { id: 1, points: [[0.89, 0.1], [0.91, 0.1], [0.91, 0.9], [0.89, 0.9]] };
  var world = worldWithBall(0.3, 0.5, 4, 0, [strip]);   // 4 desk heights a second
  run(world, 0.5, 1 / 20);                            // and a slow frame rate
  assert.ok(world.balls[0].x < 0.89, "went through the strip: x " + world.balls[0].x);
});

test("an object put down on top of a ball pushes it out", function () {
  var world = worldWithBall(0.8, 0.5, 0, 0);
  world.objects = [square(0.82, 0.5, 0.1)];
  world.step(1 / 60);
  var touch = Physics.touchPolygon(world.balls[0], world.objects[0].points);
  assert.ok(touch === null || touch.depth < 1e-6, "ball still inside the object");
});

test("a ball in the dent of a concave object is left alone", function () {
  // An L shape. Its inside corner is a dent the ball can sit in.
  var ell = { id: 1, points: [[0.5, 0.2], [0.7, 0.2], [0.7, 0.6], [1.1, 0.6], [1.1, 0.8], [0.5, 0.8]] };
  assert.strictEqual(Physics.insidePolygon(0.9, 0.4, ell.points), false);
  var world = worldWithBall(0.9, 0.4, 0, 0, [ell]);
  world.step(1 / 60);
  near(world.balls[0].x, 0.9, 1e-9, "x");
  near(world.balls[0].y, 0.4, 1e-9, "y");
});

test("bouncing around objects never adds energy", function () {
  var world = new Physics.World(ASPECT);
  world.objects = [square(0.5, 0.5, 0.12), square(1.2, 0.3, 0.08),
                   { id: 3, points: [[1.0, 0.7], [1.4, 0.65], [1.3, 0.9]] }];
  var random = sequence([0.13, 0.71, 0.42, 0.88, 0.05, 0.6, 0.33, 0.97, 0.21]);
  for (var i = 0; i < 8; i++) { world.addBall(random); }

  // One ball CAN end up faster than any started - another ball hit it -
  // but the total movement energy (sum of speed squared) must never grow.
  function energy() {
    return world.balls.reduce(function (sum, b) { return sum + b.vx * b.vx + b.vy * b.vy; }, 0);
  }
  var before = energy();
  for (var t = 0; t < 30; t += 1 / 60) {
    world.step(1 / 60);
    var now = energy();
    assert.ok(now <= before + 1e-9, "energy went up from " + before + " to " + now);
    before = now;
  }
});

/* ---- moving objects ---- */

function moving(object, vx, vy) { object.vx = vx; object.vy = vy; return object; }

test("a moving object pushes a resting ball ahead of it", function () {
  // A mug sliding right at 0.5 desk heights a second, a ball just in front.
  var mug = moving(square(0.5, 0.5, 0.1), 0.5, 0);
  var world = worldWithBall(0.6 + R + 0.001, 0.5, 0, 0, [mug]);
  mug.points.forEach(function (p) { p[0] += 0.01; });   // the mug moves into it
  world.step(1 / 60);
  assert.ok(world.balls[0].vx > 0.5, "ball should leave faster than the mug, vx " + world.balls[0].vx);
  near(world.balls[0].vy, 0, 1e-6, "vy");
});

test("a ball hit head on by a moving object bounces faster than off a still one", function () {
  var still = worldWithBall(0.3, 0.5, 0.5, 0, [square(0.6, 0.5, 0.1)]);
  var coming = worldWithBall(0.3, 0.5, 0.5, 0, [moving(square(0.6, 0.5, 0.1), -0.5, 0)]);
  run(still, 0.5);
  run(coming, 0.5);
  assert.ok(-coming.balls[0].vx > -still.balls[0].vx + 0.4,
            "moving: " + coming.balls[0].vx + ", still: " + still.balls[0].vx);
});

test("an object moving away does not pull the ball after it", function () {
  var world = worldWithBall(0.6 + R - 0.002, 0.5, 0, 0, [moving(square(0.5, 0.5, 0.1), -0.5, 0)]);
  world.step(1 / 60);
  assert.ok(world.balls[0].vx >= 0, "ball was pulled back, vx " + world.balls[0].vx);
});

test("an object that jumps over a ball pushes it out the front, not the back", function () {
  // Between camera frames a fast mug's outline lands right over the ball,
  // with the ball's centre near the mug's BACK edge. It must come out ahead.
  var mug = moving(square(0.62, 0.5, 0.1), 1.5, 0);   // spans x 0.52 to 0.72
  var world = worldWithBall(0.55, 0.5, 0, 0, [mug]);
  world.step(1 / 60);
  var ball = world.balls[0];
  assert.ok(ball.x >= 0.72 + R - 1e-6, "ball should be in front of the mug, x " + ball.x);
  assert.ok(ball.vx > 1.5, "and moving faster than it, vx " + ball.vx);
});

test("no ball goes faster than MAX_SPEED, however hard it is hit", function () {
  var bat = moving(square(0.5, 0.5, 0.1), 20, 0);
  var world = worldWithBall(0.6 + R + 0.001, 0.5, 0, 0, [bat]);
  bat.points.forEach(function (p) { p[0] += 0.01; });
  world.step(1 / 60);
  assert.ok(speed(world.balls[0]) <= S.MAX_SPEED + 1e-9, "speed " + speed(world.balls[0]));
});

test("camera objects bring their speed, stretched like the outline", function () {
  var objects = Physics.objectsFromDesk([
    { id: 3, x: 0.5, y: 0.5, vx: 0.2, vy: -0.1, outline: [[0, 0], [1, 0], [1, 1]] },
    { id: 4, x: 0.5, y: 0.5, outline: [[0, 0], [1, 0], [1, 1]] }]   // no speed: still
  , ASPECT);
  near(objects[0].vx, 0.2 * ASPECT, 1e-9, "vx");
  near(objects[0].vy, -0.1, 1e-9, "vy");
  assert.strictEqual(objects[1].vx, 0);
  assert.strictEqual(objects[1].vy, 0);
});

test("exitDistance finds the far side of a shape", function () {
  var box = square(0.5, 0.5, 0.1).points;
  near(Physics.exitDistance(0.45, 0.5, 1, 0, box), 0.15, 1e-9, "to the right");
  near(Physics.exitDistance(0.5, 0.5, 0, -1, box), 0.1, 1e-9, "upwards");
});

/* ---- balls and each other ---- */

test("two balls meeting head on swap speeds", function () {
  var world = worldWithBall(0.7, 0.5, 0.4, 0);
  world.balls.push({ id: 2, x: 0.9, y: 0.5, r: R, vx: -0.4, vy: 0, flash: 0 });
  run(world, 0.3);
  assert.ok(world.balls[0].vx < 0, "left ball should now go left");
  assert.ok(world.balls[1].vx > 0, "right ball should now go right");
  assert.ok(world.balls[1].x - world.balls[0].x >= 2 * R - 1e-6, "balls overlap");
});

/* ---- adding balls, and objects from the camera ---- */

test("a new ball is never put inside an object", function () {
  var world = new Physics.World(ASPECT);
  // Cover most of the desk, leaving the right-hand strip free.
  world.objects = [{ id: 1, points: [[0, 0], [1.4, 0], [1.4, 1], [0, 1]] }];
  for (var i = 0; i < 10; i++) {
    var ball = world.addBall();
    assert.ok(ball.x > 1.4, "ball placed inside the object at x " + ball.x);
    world.clearBalls();
  }
});

test("a new ball moves at a launch speed", function () {
  var world = new Physics.World(ASPECT);
  var ball = world.addBall(sequence([0.5, 0.5, 0.25, 0.5]));
  var expected = S.LAUNCH_SPEED[0] + 0.5 * (S.LAUNCH_SPEED[1] - S.LAUNCH_SPEED[0]);
  near(speed(ball), expected, 1e-9, "speed");
});

test("the desk holds at most MAX_BALLS", function () {
  var world = new Physics.World(ASPECT);
  for (var i = 0; i < S.MAX_BALLS + 5; i++) { world.addBall(); }
  assert.strictEqual(world.balls.length, S.MAX_BALLS);
  assert.strictEqual(world.addBall(), null);
});

test("camera objects are stretched into world units", function () {
  var objects = Physics.objectsFromDesk([
    { id: 7, x: 0.5, y: 0.5, outline: [[0, 0], [1, 0], [1, 1], [0, 1]] },
    { id: 8, x: 0.5, y: 0.5, outline: [[0, 0], [1, 1]] }          // too few points
  ], ASPECT);
  assert.strictEqual(objects.length, 1);
  assert.strictEqual(objects[0].id, 7);
  near(objects[0].points[1][0], ASPECT, 1e-9, "right-hand x");
  near(objects[0].points[2][1], 1, 1e-9, "bottom y");
});

test("a huge frame (the tab was hidden) is cut short, not jumped", function () {
  var world = worldWithBall(0.5, 0.5, 0.5, 0);
  world.step(10);                       // ten seconds in one go
  assert.ok(world.balls[0].x < 0.6, "jumped to x " + world.balls[0].x);
});

/* ---- run them ---- */

var failed = 0;
tests.forEach(function (t) {
  try {
    t.body();
    console.log("  ok    " + t.name);
  } catch (err) {
    failed++;
    console.log("  FAIL  " + t.name + "\n        " + err.message);
  }
});

if (failed) {
  console.log("\n" + failed + " of " + tests.length + " tests failed");
  process.exit(1);
}
console.log("\n" + tests.length + " tests pass");
