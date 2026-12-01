// One room a day, the same for everyone. You move, then the guards do. Take the gem, get out.
var rules = (function () {
  var N = 9, SIGHT = 3, GUARDS = 3, TRIES = 600, MIN_PAR = 18, MAX_PAR = 60;
  var MOVES = { up: [0, -1], down: [0, 1], left: [-1, 0], right: [1, 0], wait: [0, 0] };
  var DOOR = { x: 0, y: N - 1 };

  function open(level, x, y) { return x >= 0 && y >= 0 && x < N && y < N && !level.walls.has(y * N + x); }
  // A guard walks as far as it can one way, then back.
  function beat(level, x, y, dx, dy) {
    var out = [];
    while (open(level, x, y) && out.length < 5) { out.push({ x: x, y: y, dx: dx, dy: dy }); x += dx; y += dy; }
    var home = out.slice(1, -1).reverse().map(function (p) { return { x: p.x, y: p.y, dx: -dx, dy: -dy }; });
    var end = out[out.length - 1];
    if (end) out[out.length - 1] = { x: end.x, y: end.y, dx: -dx, dy: -dy };
    return out.concat(home);
  }
  function guardsAt(level, time) { return level.beats.map(function (b) { return b[time % b.length]; }); }
  function watched(level, time) {
    var seen = new Set();
    guardsAt(level, time).forEach(function (g) {
      seen.add(g.y * N + g.x);
      for (var i = 1; i <= SIGHT && open(level, g.x + g.dx * i, g.y + g.dy * i); i++) seen.add((g.y + g.dy * i) * N + g.x + g.dx * i);
    });
    return seen;
  }
  function layout(random) {
    var level = { walls: new Set(), beats: [], gem: { x: 5 + below(random, 4), y: below(random, 4) } };
    for (var i = 0; i < 20; i++) level.walls.add(below(random, N * N));
    level.walls.delete(DOOR.y * N + DOOR.x); level.walls.delete(level.gem.y * N + level.gem.x);
    while (level.beats.length < GUARDS) {
      var way = pick(random, [[1, 0], [0, 1]]), b = beat(level, below(random, N), below(random, N), way[0], way[1]);
      if (b.length >= 4) level.beats.push(b);
    }
    return level;
  }
  // Breadth-first over place, gem and the guards' clock. Returns the shortest moves, or null.
  function solve(level) {
    var period = level.beats.reduce(function (n, b) { return lcm(n, b.length); }, 1), seenAt = [], first = { x: DOOR.x, y: DOOR.y, gem: false, t: 0, path: null };
    for (var t = 0; t < period; t++) seenAt.push(watched(level, t));
    var queue = [first], visited = new Set();
    for (var at = 0; at < queue.length; at++) {
      var now = queue[at];
      if (now.gem && now.x === DOOR.x && now.y === DOOR.y) return unwind(now);
      Object.keys(MOVES).forEach(function (name) { visit(level, now, name, seenAt[(now.t + 1) % period], period, visited, queue); });
    }
    return null;
  }
  function visit(level, now, name, seen, period, visited, queue) {
    var x = now.x + MOVES[name][0], y = now.y + MOVES[name][1], t = (now.t + 1) % period;
    if (!open(level, x, y) || seen.has(y * N + x)) return;
    var gem = now.gem || (x === level.gem.x && y === level.gem.y), key = ((t * N + y) * N + x) * 2 + (gem ? 1 : 0);
    if (visited.has(key)) return;
    visited.add(key); queue.push({ x: x, y: y, gem: gem, t: t, move: name, path: now });
  }
  function unwind(node) { var out = []; for (; node.path; node = node.path) out.unshift(node.move); return out; }
  function lcm(a, b) { var x = a, y = b; while (y) { var r = x % y; x = y; y = r; } return a * b / x; }

  // Tries rooms until the solver can finish one that takes some thought.
  function start(seed) {
    var random = rng(seed);
    for (var i = 0; i < TRIES; i++) {
      var level = layout(random), path = watched(level, 0).has(DOOR.y * N + DOOR.x) ? null : solve(level);
      if (path && path.length >= MIN_PAR && path.length <= MAX_PAR) return again({ level: level, par: path.length });
    }
    throw new Error("No room for seed " + seed);
  }
  function again(s) { return { level: s.level, par: s.par, x: DOOR.x, y: DOOR.y, time: 0, gem: false, over: false, won: false }; }
  function move(s, name) {
    var x = s.x + MOVES[name][0], y = s.y + MOVES[name][1];
    if (s.over || !open(s.level, x, y)) return false;
    s.x = x; s.y = y; s.time++;
    if (x === s.level.gem.x && y === s.level.gem.y) s.gem = true;
    s.won = s.gem && x === DOOR.x && y === DOOR.y && !watched(s.level, s.time).has(y * N + x);
    s.over = s.won || watched(s.level, s.time).has(y * N + x);
    return true;
  }
  return { start: start, again: again, move: move, solve: solve, guardsAt: guardsAt, watched: watched, N: N, DOOR: DOOR };
})();
