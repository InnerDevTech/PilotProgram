/* ==================================================================
 * Jarvis Desk - the physics for the balls of light (Sprint 4)
 *
 * Balls bounce off the four edges of the desk, off the real objects the
 * camera finds, and off each other. This file only does the maths: it
 * never draws anything and never touches the page, so the same code runs
 * in the browser and in the tests:
 *
 *     node tests/test_physics.js
 *
 * UNITS. The world is the desk, measured in DESK HEIGHTS: the top edge is
 * y = 0, the bottom edge is y = 1, and the right edge is x = aspect, where
 * aspect is the projection's width divided by its height (about 1.78 for
 * 16:9). Measuring both directions in the same unit is what keeps balls
 * round and bounces honest. Speeds are desk heights per second.
 *
 * The camera sends objects in desk coordinates (0 to 1 both ways), so
 * objectsFromDesk() stretches their x by the aspect on the way in.
 *
 * MOVING OBJECTS. Each object can carry a speed (vx, vy). A ball hit by a
 * moving object is bounced off it as seen FROM the object, so a slid mug
 * hands the ball its own speed - that is what makes it a push.
 *
 * HANDS. The page adds the hand's outline as one more moving object, so
 * a sweep of the hand pushes a ball and a still hand is a wall.
 * ================================================================== */

(function (root) {
  "use strict";

  /* ---- the knobs: tune these, and log each change in the team notes ---- */

  var BALL_RADIUS = 0.025;   // desk heights: 2.5% of the desk's height
  var WALL_BOUNCE = 0.95;    // speed kept after hitting an edge (1 = all of it)
  var OBJECT_BOUNCE = 0.85;  // speed kept after hitting an object
  var BALL_BOUNCE = 0.95;    // speed kept when two balls hit each other
  var FRICTION = 0.05;       // how quickly balls slow down, per second
  var STOP_SPEED = 0.01;     // slower than this, a ball just stops
  var LAUNCH_SPEED = [0.45, 0.75];   // a new ball's speed: somewhere in here
  var MAX_BALLS = 20;
  var MAX_SPEED = 3;         // desk heights a second: a hard flick stays on the desk

  // Moves are cut into small slices so a fast ball cannot jump clean
  // through a thin object between two frames.
  var MAX_SLICE = 1 / 240;   // seconds
  var MAX_DT = 0.05;         // a frame longer than this (a hiccup) is cut short

  /* ---- small vector helpers ---- */

  function dot(ax, ay, bx, by) { return ax * bx + ay * by; }

  // The point on segment a-b closest to p, as {x, y}.
  function closestOnSegment(px, py, ax, ay, bx, by) {
    var ex = bx - ax;
    var ey = by - ay;
    var lengthSquared = ex * ex + ey * ey;
    var t = lengthSquared > 0 ? dot(px - ax, py - ay, ex, ey) / lengthSquared : 0;
    t = Math.max(0, Math.min(1, t));
    return { x: ax + ex * t, y: ay + ey * t };
  }

  // Is point p inside the polygon? Counts how many edges a line going right
  // from p crosses: odd means inside. Works for dented (concave) outlines.
  function insidePolygon(px, py, points) {
    var inside = false;
    for (var i = 0, j = points.length - 1; i < points.length; j = i++) {
      var xi = points[i][0], yi = points[i][1];
      var xj = points[j][0], yj = points[j][1];
      if ((yi > py) !== (yj > py) &&
          px < xi + (py - yi) * (xj - xi) / (yj - yi)) {
        inside = !inside;
      }
    }
    return inside;
  }

  // How far to go from p in direction (dx, dy) - a unit vector - to be
  // clear of the polygon for good: the last place the line crosses an edge.
  function exitDistance(px, py, dx, dy, points) {
    var furthest = 0;
    for (var i = 0, j = points.length - 1; i < points.length; j = i++) {
      var ax = points[j][0], ay = points[j][1];
      var ex = points[i][0] - ax, ey = points[i][1] - ay;
      var cross = dx * ey - dy * ex;
      if (Math.abs(cross) < 1e-12) { continue; }            // parallel
      var t = ((ax - px) * ey - (ay - py) * ex) / cross;     // along the line
      var u = ((ax - px) * dy - (ay - py) * dx) / cross;     // along the edge
      if (t > furthest && u >= 0 && u <= 1) { furthest = t; }
    }
    return furthest;
  }

  // Where the ball touches the polygon, if it does.
  // Returns null, or {nx, ny, depth}: the direction to push the ball out
  // (a unit vector) and how far it has to go.
  function touchPolygon(ball, points) {
    if (!points || points.length < 3) { return null; }

    var best = null;
    var bestSquared = Infinity;
    for (var i = 0, j = points.length - 1; i < points.length; j = i++) {
      var c = closestOnSegment(ball.x, ball.y,
                               points[j][0], points[j][1], points[i][0], points[i][1]);
      var dx = ball.x - c.x;
      var dy = ball.y - c.y;
      var squared = dx * dx + dy * dy;
      if (squared < bestSquared) { bestSquared = squared; best = c; }
    }

    var distance = Math.sqrt(bestSquared);
    var inside = insidePolygon(ball.x, ball.y, points);

    if (!inside && distance >= ball.r) { return null; }

    var nx, ny;
    if (distance > 1e-9) {
      nx = (ball.x - best.x) / distance;
      ny = (ball.y - best.y) / distance;
      // The centre is inside, so "away from the edge" points further in:
      // turn it round to point out of the object.
      if (inside) { nx = -nx; ny = -ny; }
    } else {
      nx = 0; ny = -1;   // exactly on the edge: any way out will do
    }

    return { nx: nx, ny: ny, depth: inside ? distance + ball.r : ball.r - distance };
  }

  /* ---- the world ---- */

  function World(aspect) {
    this.width = aspect > 0 ? aspect : 16 / 9;
    this.height = 1;
    this.balls = [];
    this.objects = [];      // [{id, points: [[x, y], ...], vx, vy}] in world units
    this._nextId = 1;
  }

  // Objects as the bridge sends them (desk coordinates, 0 to 1) turned into
  // world units: the outline, and the speed if it has one.
  World.prototype.setObjects = function (deskObjects) {
    this.objects = objectsFromDesk(deskObjects, this.width);
  };

  // A new ball somewhere random that is not inside an object, heading off
  // in a random direction. `random` is Math.random unless a test passes one.
  // Returns the ball, or null when the desk already has MAX_BALLS.
  World.prototype.addBall = function (random) {
    random = random || Math.random;
    if (this.balls.length >= MAX_BALLS) { return null; }

    var r = BALL_RADIUS;
    var x = this.width / 2;
    var y = 0.5;
    for (var tries = 0; tries < 50; tries++) {
      x = r + random() * (this.width - 2 * r);
      y = r + random() * (this.height - 2 * r);
      if (!this._hitsSomething(x, y, r)) { break; }
    }

    var angle = random() * Math.PI * 2;
    var speed = LAUNCH_SPEED[0] + random() * (LAUNCH_SPEED[1] - LAUNCH_SPEED[0]);

    var ball = {
      id: this._nextId++,
      x: x, y: y, r: r,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      flash: 0              // 1 just after a hit, fading to 0: for drawing
    };
    this.balls.push(ball);
    return ball;
  };

  World.prototype.clearBalls = function () { this.balls = []; };

  World.prototype._hitsSomething = function (x, y, r) {
    var probe = { x: x, y: y, r: r * 1.5 };
    for (var i = 0; i < this.objects.length; i++) {
      if (touchPolygon(probe, this.objects[i].points)) { return true; }
    }
    for (var j = 0; j < this.balls.length; j++) {
      var other = this.balls[j];
      if (Math.hypot(other.x - x, other.y - y) < other.r + r * 1.5) { return true; }
    }
    return false;
  };

  // Move everything forward by dt seconds.
  World.prototype.step = function (dt) {
    dt = Math.min(Math.max(dt, 0), MAX_DT);
    var slices = Math.max(1, Math.ceil(dt / MAX_SLICE));
    var slice = dt / slices;

    for (var s = 0; s < slices; s++) {
      for (var i = 0; i < this.balls.length; i++) {
        var ball = this.balls[i];
        ball.x += ball.vx * slice;
        ball.y += ball.vy * slice;
        this._bounceOffObjects(ball);
        this._bounceOffWalls(ball);
      }
      this._bounceBallsOffEachOther();
    }

    // Friction and the fading flash, once per frame.
    var keep = Math.exp(-FRICTION * dt);
    for (var k = 0; k < this.balls.length; k++) {
      var b = this.balls[k];
      b.vx *= keep;
      b.vy *= keep;
      if (Math.hypot(b.vx, b.vy) < STOP_SPEED) { b.vx = 0; b.vy = 0; }
      b.flash = Math.max(0, b.flash - dt * 4);
    }
  };

  World.prototype._bounceOffWalls = function (ball) {
    var hit = false;
    if (ball.x < ball.r)               { ball.x = ball.r;               ball.vx =  Math.abs(ball.vx) * WALL_BOUNCE; hit = true; }
    if (ball.x > this.width - ball.r)  { ball.x = this.width - ball.r;  ball.vx = -Math.abs(ball.vx) * WALL_BOUNCE; hit = true; }
    if (ball.y < ball.r)               { ball.y = ball.r;               ball.vy =  Math.abs(ball.vy) * WALL_BOUNCE; hit = true; }
    if (ball.y > this.height - ball.r) { ball.y = this.height - ball.r; ball.vy = -Math.abs(ball.vy) * WALL_BOUNCE; hit = true; }
    return hit;
  };

  World.prototype._bounceOffObjects = function (ball) {
    for (var i = 0; i < this.objects.length; i++) {
      var object = this.objects[i];
      var touch = touchPolygon(ball, object.points);
      if (!touch) { continue; }

      var ovx = object.vx || 0;
      var ovy = object.vy || 0;
      var objectSpeed = Math.hypot(ovx, ovy);

      // A moving object that has swallowed the ball's centre (it moved a
      // long way between camera frames) shoves it out the FRONT, the way it
      // is going - not out of whichever edge happens to be nearest, which
      // could be the back and would look like the ball went through it.
      if (objectSpeed > 1e-6 && insidePolygon(ball.x, ball.y, object.points)) {
        var dx = ovx / objectSpeed, dy = ovy / objectSpeed;
        var out = exitDistance(ball.x, ball.y, dx, dy, object.points);
        ball.x += dx * (out + ball.r);
        ball.y += dy * (out + ball.r);
        touch = { nx: dx, ny: dy, depth: 0 };
      } else {
        // Push the ball out so it is just touching the edge...
        ball.x += touch.nx * touch.depth;
        ball.y += touch.ny * touch.depth;
      }

      // ...and, if it was heading in - as seen from the object - reflect it
      // off the edge like a mirror. Only the part of the speed going INTO
      // the object is turned round; a moving object adds its own speed.
      var into = dot(ball.vx - ovx, ball.vy - ovy, touch.nx, touch.ny);
      if (into < 0) {
        ball.vx -= (1 + OBJECT_BOUNCE) * into * touch.nx;
        ball.vy -= (1 + OBJECT_BOUNCE) * into * touch.ny;
        ball.flash = 1;
        limitSpeed(ball);
      }
    }
  };

  function limitSpeed(ball) {
    var speed = Math.hypot(ball.vx, ball.vy);
    if (speed > MAX_SPEED) {
      ball.vx *= MAX_SPEED / speed;
      ball.vy *= MAX_SPEED / speed;
    }
  }

  // Equal balls: on a hit they swap the part of their speeds along the line
  // between their centres, like snooker balls.
  World.prototype._bounceBallsOffEachOther = function () {
    var balls = this.balls;
    for (var i = 0; i < balls.length; i++) {
      for (var j = i + 1; j < balls.length; j++) {
        var a = balls[i], b = balls[j];
        var dx = b.x - a.x, dy = b.y - a.y;
        var distance = Math.hypot(dx, dy);
        var reach = a.r + b.r;
        if (distance >= reach || distance < 1e-9) { continue; }

        var nx = dx / distance, ny = dy / distance;

        // Pull them apart so they are just touching.
        var overlap = (reach - distance) / 2;
        a.x -= nx * overlap; a.y -= ny * overlap;
        b.x += nx * overlap; b.y += ny * overlap;

        var closing = dot(a.vx - b.vx, a.vy - b.vy, nx, ny);
        if (closing <= 0) { continue; }   // already moving apart

        var push = closing * (1 + BALL_BOUNCE) / 2;
        a.vx -= push * nx; a.vy -= push * ny;
        b.vx += push * nx; b.vy += push * ny;
        a.flash = b.flash = 1;
      }
    }
  };

  /* ---- talking to the rest of the page ---- */

  function objectsFromDesk(deskObjects, aspect) {
    var out = [];
    if (!deskObjects) { return out; }
    for (var i = 0; i < deskObjects.length; i++) {
      var object = deskObjects[i];
      if (!object || !object.outline || object.outline.length < 3) { continue; }
      var points = [];
      for (var p = 0; p < object.outline.length; p++) {
        points.push([object.outline[p][0] * aspect, object.outline[p][1]]);
      }
      out.push({ id: object.id, points: points,
                 vx: (object.vx || 0) * aspect, vy: object.vy || 0 });
    }
    return out;
  }

  var Physics = {
    World: World,
    objectsFromDesk: objectsFromDesk,
    touchPolygon: touchPolygon,
    insidePolygon: insidePolygon,
    exitDistance: exitDistance,
    settings: {
      BALL_RADIUS: BALL_RADIUS, WALL_BOUNCE: WALL_BOUNCE,
      OBJECT_BOUNCE: OBJECT_BOUNCE, BALL_BOUNCE: BALL_BOUNCE,
      FRICTION: FRICTION, STOP_SPEED: STOP_SPEED,
      LAUNCH_SPEED: LAUNCH_SPEED, MAX_BALLS: MAX_BALLS, MAX_SPEED: MAX_SPEED
    }
  };

  // In Node (the tests) this is a module; in the browser it is window.Physics.
  if (typeof module !== "undefined" && module.exports) {
    module.exports = Physics;
  } else {
    root.Physics = Physics;
  }
}(this));
