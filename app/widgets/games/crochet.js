// Crochet in the round: each round must end on its stitch count, with the shaping spread evenly.
var rules = (function () {
  var SHAPES = [
    { name: "Ball", rounds: [6, 12, 18, 18, 12, 6] },
    { name: "Egg", rounds: [6, 9, 12, 12, 8, 4] },
    { name: "Mushroom", rounds: [6, 12, 18, 9, 9, 9] },
    { name: "Pear", rounds: [5, 10, 15, 15, 10, 8, 4] },
    { name: "Whale", rounds: [6, 12, 15, 18, 18, 12, 6, 4] },
  ];
  // What each stitch uses from the round below, and leaves.
  var STITCHES = { sc: { uses: 1, makes: 1 }, inc: { uses: 1, makes: 2 }, dec: { uses: 2, makes: 1 } };

  function start(level) { return { shape: SHAPES[level], level: level, round: 1, below: SHAPES[level].rounds[0], used: 0, made: 0, work: [], grades: [], over: false, won: false }; }
  function target(s) { return s.shape.rounds[s.round]; }
  function canWork(s, name) { return !s.over && s.used + STITCHES[name].uses <= s.below; }

  // The best spread of n shapings over the round differs by at most one between gaps.
  function evenness(work) {
    var at = work.map(function (w, i) { return w === "sc" ? -1 : i; }).filter(function (i) { return i >= 0; });
    if (at.length < 2) return 1;
    var gaps = at.map(function (p, i) { return i + 1 < at.length ? at[i + 1] - p : at[0] + work.length - p; });
    return Math.max(0, 1 - Math.max(0, Math.max.apply(null, gaps) - Math.min.apply(null, gaps) - 1) * 0.25);
  }
  function work(s, name) {
    if (!canWork(s, name)) return "no";
    s.used += STITCHES[name].uses; s.made += STITCHES[name].makes; s.work.push(name);
    if (s.used < s.below) return "ok";
    if (s.made !== target(s)) { frog(s); return "miss"; }
    s.grades.push(evenness(s.work)); s.below = s.made; s.round++; frog(s);
    if (s.round === s.shape.rounds.length) s.over = s.won = true;
    return "round";
  }
  // Pull this round out and start it again.
  function frog(s) { s.used = 0; s.made = 0; s.work = []; }
  function score(s) { return s.grades.length ? Math.round(100 * s.grades.reduce(function (a, b) { return a + b; }, 0) / (s.shape.rounds.length - 1)) : 0; }

  return { start: start, work: work, canWork: canWork, frog: frog, target: target, score: score, SHAPES: SHAPES, LEVELS: SHAPES.length, STITCHES: STITCHES };
})();
