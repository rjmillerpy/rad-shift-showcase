// Steer cloth under the needle along a chalk line; every stitch is measured.
var rules = (function () {
  var WIDTH = 480, STEER = 190, SLOW = 60, FAST = 130, STITCH_EVERY = 12, GOOD = 8, LENGTHS = [700, 900, 1100, 1300, 1500];
  var NAMES = ["Tea towel", "Cushion cover", "Tote bag", "Apron", "Summer dress"];

  // The chalk line: a few slow waves, gentle at the ends so it can be started and finished.
  function line(seed, level) {
    var random = rng(seed), waves = [];
    for (var i = 0; i < 3; i++) waves.push({ size: (22 + 8 * level) * (0.5 + random() / 2) / (i + 1), length: (420 - 40 * level) / (i + 1), phase: random() * 6.28 });
    return function (y) {
      var ease = clamp(y / 150, 0, 1);
      return WIDTH / 2 + ease * waves.reduce(function (sum, w) { return sum + w.size * Math.sin(y / w.length * 6.28 + w.phase); }, 0);
    };
  }

  function start(seed, level) { return { level: level, name: NAMES[level], length: LENGTHS[level], line: line(seed, level), y: 0, x: WIDTH / 2, stitches: [], over: false }; }

  function step(s, want, dt) {
    if (s.over) return;
    s.x = clamp(s.x + clamp(want.steer, -1, 1) * STEER * dt, 0, WIDTH);
    s.y += (want.fast ? FAST : SLOW) * dt;
    if (Math.floor(s.y / STITCH_EVERY) >= s.stitches.length) s.stitches.push({ x: s.x, y: s.y, off: Math.abs(s.x - s.line(s.y)) });
    s.over = s.y >= s.length;
  }

  function straight(s) { return s.stitches.filter(function (t) { return t.off <= GOOD; }).length / Math.max(1, s.stitches.length); }
  // Percent of stitches on the line; 70 passes.
  function score(s) { return Math.round(100 * straight(s)); }

  return { start: start, step: step, score: score, WIDTH: WIDTH, LEVELS: NAMES.length, PASS: 70, GOOD: GOOD };
})();
