// Tow drifting junk to the depot on a springy tether, past a planet that pulls at everything.
var rules = (function () {
  var W = 480, H = 320, PLANET = { x: 240, y: 160, r: 34 }, DEPOT = { x: 430, y: 270, r: 26 };
  var PULL = 420000, MIN_PULL_DISTANCE = 60, THRUST = 130, DRAG = 0.25, ROPE = 46, SPRING = 9, GRAB = 30, TIME = 90, JUNK = 6, TOP = 220;

  function junkAt(random) {
    var angle = random() * 6.28, r = 90 + random() * 55, side = Math.sqrt(PULL / r) * 0.9;
    return { x: PLANET.x + r * Math.cos(angle), y: PLANET.y + r * Math.sin(angle), vx: -side * Math.sin(angle), vy: side * Math.cos(angle), r: r, angle: angle };
  }
  function start(seed) {
    var random = rng(seed), junk = [];
    for (var i = 0; i < JUNK; i++) junk.push(junkAt(random));
    return { ship: { x: 50, y: 50, vx: 0, vy: 0 }, junk: junk, tow: null, saved: 0, left: TIME, over: false, won: false };
  }
  function distance(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

  function fall(body, strength, dt) {
    var d = distance(body, PLANET), a = strength * PULL / Math.pow(Math.max(d, MIN_PULL_DISTANCE), 2);
    body.vx += (PLANET.x - body.x) / d * a * dt; body.vy += (PLANET.y - body.y) / d * a * dt;
  }
  function move(body, dt) {
    var speed = Math.hypot(body.vx, body.vy), keep = (speed > TOP ? TOP / speed : 1) * (1 - DRAG * dt);
    body.vx *= keep; body.vy *= keep; body.x += body.vx * dt; body.y += body.vy * dt;
    if (body.x < 8 || body.x > W - 8) body.vx *= -0.5;
    if (body.y < 8 || body.y > H - 8) body.vy *= -0.5;
    body.x = clamp(body.x, 8, W - 8); body.y = clamp(body.y, 8, H - 8);
  }
  function tug(ship, junk, dt) {
    var d = distance(ship, junk), stretch = Math.max(0, d - ROPE), fx = (ship.x - junk.x) / (d || 1) * stretch * SPRING * dt, fy = (ship.y - junk.y) / (d || 1) * stretch * SPRING * dt;
    junk.vx += fx; junk.vy += fy; ship.vx -= fx * 0.3; ship.vy -= fy * 0.3;
  }
  function orbit(junk, dt) {
    junk.angle += Math.sqrt(PULL / junk.r) / junk.r * 0.25 * dt;
    junk.x = PLANET.x + junk.r * Math.cos(junk.angle); junk.y = PLANET.y + junk.r * Math.sin(junk.angle);
  }
  function grab(s) { s.tow = s.junk.find(function (j) { return distance(j, s.ship) < GRAB; }) || null; if (s.tow) { s.tow.vx = s.ship.vx; s.tow.vy = s.ship.vy; } }

  function step(s, want, dt) {
    if (s.over) return;
    var ship = s.ship;
    ship.vx += want.x * THRUST * dt; ship.vy += want.y * THRUST * dt;
    fall(ship, 0.35, dt); move(ship, dt);
    s.junk.forEach(function (j) { if (j !== s.tow) orbit(j, dt); });
    if (!s.tow) grab(s);
    if (s.tow) { tug(ship, s.tow, dt); fall(s.tow, 0.35, dt); move(s.tow, dt); }
    if (s.tow && distance(s.tow, DEPOT) < DEPOT.r) { s.junk = s.junk.filter(function (j) { return j !== s.tow; }); s.tow = null; s.saved++; }
    s.left -= dt; s.won = s.junk.length === 0;
    s.over = s.won || s.left <= 0 || distance(ship, PLANET) < PLANET.r + 6;
  }
  return { start: start, step: step, score: function (s) { return s.saved * 100 + (s.won ? Math.ceil(s.left) * 5 : 0); }, distance: distance, W: W, H: H, PLANET: PLANET, DEPOT: DEPOT, JUNK: JUNK };
})();
