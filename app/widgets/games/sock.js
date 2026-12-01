// A sock has escaped the laundry and is running along the washing line.
var rules = (function () {
  var GRAVITY = 1500, JUMP = 560, START_SPEED = 190, TOP_SPEED = 430, SPEED_UP = 5, SOCK_X = 80;
  var SOCK_W = 22, TALL = 40, SHORT = 20, FIRST_AT = 420, AIR_TIME = 2 * JUMP / GRAVITY;
  var KINDS = { peg: { low: 0, high: 26, w: 16 }, basket: { low: 0, high: 38, w: 34 }, bird: { low: 26, high: 60, w: 26 } };

  function start(seed) { return { random: rng(seed), x: 0, y: 0, vy: 0, duck: false, speed: START_SPEED, things: [], next: FIRST_AT, over: false }; }

  // The gap always leaves room to land and react, however fast it has become.
  function place(s) {
    while (s.next < s.x + 900) {
      s.things.push({ kind: pick(s.random, Object.keys(KINDS)), x: s.next });
      s.next += s.speed * (AIR_TIME + 0.35 + s.random() * 0.7);
    }
    s.things = s.things.filter(function (t) { return t.x > s.x - 200; });
  }

  function hits(s, t) {
    var kind = KINDS[t.kind], left = s.x + SOCK_X, top = s.y + (s.duck ? SHORT : TALL);
    return t.x < left + SOCK_W && t.x + kind.w > left && s.y < kind.high && top > kind.low;
  }

  function step(s, want, dt) {
    if (s.over) return;
    s.speed = Math.min(TOP_SPEED, s.speed + SPEED_UP * dt);
    s.x += s.speed * dt;
    if (want.up && s.y === 0) s.vy = JUMP;
    s.vy -= GRAVITY * dt * (want.down && s.y > 0 ? 2 : 1);
    s.y = Math.max(0, s.y + s.vy * dt);
    if (s.y === 0) s.vy = 0;
    s.duck = Boolean(want.down) && s.y === 0;
    place(s);
    s.over = s.things.some(function (t) { return hits(s, t); });
  }

  return { start: start, step: step, score: function (s) { return Math.floor(s.x / 50); }, KINDS: KINDS, SOCK_X: SOCK_X, TALL: TALL, SHORT: SHORT, SOCK_W: SOCK_W };
})();
