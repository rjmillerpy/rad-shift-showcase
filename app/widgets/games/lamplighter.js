// Turn mirrors and prisms until the lamp's light reaches every window.
var rules = (function () {
  var N = 7, LEVELS = [4, 6, 8, 10, 12], MIN_WINDOWS = 3, TRIES = 400;
  // Directions: 0 right, 1 down, 2 left, 3 up.
  var DX = [1, 0, -1, 0], DY = [0, 1, 0, -1];
  // Where each piece sends light. "/" turns right into up; "\\" turns right into down.
  var SLASH = [3, 2, 1, 0], BACK = [1, 0, 3, 2];

  function exits(cell, dir) {
    if (cell.kind === "mirror") return [cell.turned ? BACK[dir] : SLASH[dir]];
    // A prism also lets the light through.
    if (cell.kind === "prism") return [dir, cell.turned ? BACK[dir] : SLASH[dir]];
    return cell.kind === "wall" ? [] : [dir];
  }
  // Every cell the light crosses. A direction is followed once per cell, so loops end.
  function trace(s) {
    var lit = new Set(), seen = new Set(), rays = [{ x: 0, y: s.lampY, dir: 0 }];
    while (rays.length) {
      var ray = rays.pop(), at = ray.y * N + ray.x;
      if (ray.x < 0 || ray.y < 0 || ray.x >= N || ray.y >= N || seen.has(at * 4 + ray.dir)) continue;
      seen.add(at * 4 + ray.dir); lit.add(at);
      rays = rays.concat(exits(s.cells[at], ray.dir).map(function (d) { return { x: ray.x + DX[d], y: ray.y + DY[d], dir: d }; }));
    }
    return lit;
  }
  function kindFor(random) { var n = random(); return n < 0.7 ? "mirror" : n < 0.9 ? "prism" : "wall"; }

  function scatter(random, pieces) {
    var cells = [];
    for (var i = 0; i < N * N; i++) cells.push({ kind: "empty", turned: false });
    shuffle(random, cells.map(function (_, i) { return i; })).slice(0, pieces * 2).forEach(function (i) { cells[i] = { kind: kindFor(random), turned: random() < 0.5 }; });
    return { cells: cells, lampY: below(random, N), windows: [], moves: 0, won: false };
  }
  // Lights a finished board, hangs windows on its light, then turns pieces away: always solvable.
  function start(seed, level) {
    var random = rng(seed * 8 + level);
    for (var t = 0; t < TRIES; t++) {
      var s = scatter(random, LEVELS[level]), lit = Array.from(trace(s));
      var used = lit.filter(function (i) { return /mirror|prism/.test(s.cells[i].kind); });
      var dark = lit.filter(function (i) { return s.cells[i].kind === "empty"; }).slice(2);
      if (used.length < Math.min(6, 2 + level) || dark.length < MIN_WINDOWS) continue;
      s.windows = shuffle(random, dark).slice(0, MIN_WINDOWS + Math.floor(level / 2));
      s.answer = used.filter(function (i) { return s.cells[i].turned; });
      s.cells.forEach(function (c) { c.turned = /mirror|prism/.test(c.kind) && random() < 0.5; });
      if (!solved(s)) return s;
    }
    throw new Error("No board for seed " + seed);
  }
  function solved(s) { var lit = trace(s); return s.windows.every(function (w) { return lit.has(w); }); }
  function turn(s, i) {
    if (s.won || !/mirror|prism/.test(s.cells[i].kind)) return false;
    s.cells[i].turned = !s.cells[i].turned; s.moves++; s.won = solved(s);
    return true;
  }
  // Puts every piece as it was when the windows were hung.
  function reveal(s) { s.cells.forEach(function (c, i) { if (/mirror|prism/.test(c.kind)) c.turned = s.answer.indexOf(i) >= 0; }); s.won = solved(s); return s.won; }

  return { start: start, turn: turn, trace: trace, solved: solved, reveal: reveal, N: N, LEVELS: LEVELS.length };
})();
