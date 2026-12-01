// A rock pool that mostly runs itself. Nudge it, once a tide, until it holds steady.
var rules = (function () {
  var KINDS = ["algae", "snail", "crab", "star"], BAND = { algae: [30, 75], snail: [12, 30], crab: [4, 13], star: [2, 7] };
  var STEADY = 18, BUDGET = 10, TRIES = 50, TIDES = 60, NUDGES = { algae: 18, snail: 7, crab: 4, star: 2 }, ROOM = 100, TOP = 120;

  function fill(seed) {
    var random = rng(seed), pool = {};
    KINDS.forEach(function (k) { pool[k] = BAND[k][0] * (0.4 + random() * 0.8); });
    pool[pick(random, KINDS)] *= 2.6;
    return { random: random, pool: pool, tide: 0, steady: 0, nudges: BUDGET, history: [], over: false, won: false };
  }
  // A pool that would settle without help is no game, so it is passed over.
  function start(seed) {
    for (var i = 0; i < TRIES; i++) {
      var left = fill(seed + i * 7919);
      while (!left.over) tide(left, null);
      if (!left.won) return fill(seed + i * 7919);
    }
    throw new Error("No pool for seed " + seed);
  }
  // Algae grow; snails graze; crabs eat snails; stars eat snails and crabs. Everything else dies back.
  function live(pool, random) {
    var a = pool.algae, n = pool.snail, c = pool.crab, t = pool.star, weather = 0.9 + random() * 0.2;
    return {
      algae: a + 0.42 * a * (1 - a / ROOM) * weather - 0.0105 * a * n + 0.6,
      snail: n + 0.0052 * a * n - 0.013 * n * c - 0.006 * n * t - 0.11 * n,
      crab: c + 0.0060 * n * c - 0.012 * c * t - 0.075 * c,
      star: t + 0.0040 * c * t + 0.0016 * n * t - 0.065 * t,
    };
  }
  function inBand(s, k) { return s.pool[k] >= BAND[k][0] && s.pool[k] <= BAND[k][1]; }
  function dead(s) { return KINDS.some(function (k) { return s.pool[k] < 0.5; }); }

  function canNudge(s) { return !s.over && s.nudges > 0; }

  // act: null to watch, or { kind, sign }: add some (1) or move some to another pool (-1).
  function tide(s, act) {
    if (s.over) return;
    if (act && canNudge(s)) { s.nudges--; s.pool[act.kind] = clamp(s.pool[act.kind] + act.sign * NUDGES[act.kind], 0, TOP); }
    var next = live(s.pool, s.random);
    KINDS.forEach(function (k) { s.pool[k] = clamp(next[k], 0, TOP); });
    s.tide++; s.steady = KINDS.every(function (k) { return inBand(s, k); }) ? s.steady + 1 : 0;
    s.history.push(Object.assign({}, s.pool));
    s.won = s.steady >= STEADY; s.over = s.won || dead(s) || s.tide >= TIDES;
  }
  return { start: start, tide: tide, canNudge: canNudge, inBand: inBand, dead: dead, score: function (s) { return s.won ? 100 + (TIDES - s.tide) * 2 : 0; }, KINDS: KINDS, BAND: BAND, STEADY: STEADY, BUDGET: BUDGET, TIDES: TIDES };
})();
