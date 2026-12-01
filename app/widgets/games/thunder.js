// You are a small storm cloud. Water the fields, spare the town, refill at the lake.
var rules = (function () {
  var W = 480, SPEED = 170, TANK = 100, RAIN = 34, FILL = 60, SOAK = 24, DRY = 2.6, GROW = 6.5, LOW = 30, HIGH = 75, TIME = 100, REACH = 31;
  var CROW_EVERY = 9, CROW_EATS = 5, ZAP_COST = 12, ZAP_WAIT = 0.6, FLOOD = 100;
  var PLOTS = [{ kind: "lake", x: 40 }, { kind: "field", x: 120 }, { kind: "field", x: 190 }, { kind: "town", x: 260 }, { kind: "field", x: 330 }, { kind: "field", x: 394 }, { kind: "town", x: 458 }];

  function start(seed) {
    return { random: rng(seed), x: 40, water: TANK, left: TIME, flood: 0, wait: 0, crowIn: CROW_EVERY, over: false, won: false,
      plots: PLOTS.map(function (p) { return { kind: p.kind, x: p.x, wet: 40, grown: 0, crow: false }; }) };
  }
  function under(s) { return s.plots.find(function (p) { return Math.abs(p.x - s.x) < REACH; }) || null; }

  function rain(s, want, dt) {
    var below = under(s);
    if (below && below.kind === "lake") { s.water = Math.min(TANK, s.water + FILL * dt); return; }
    if (!want.rain || s.water <= 0) return;
    s.water = Math.max(0, s.water - RAIN * dt);
    if (!below) return;
    if (below.kind === "town") s.flood = Math.min(FLOOD, s.flood + SOAK * dt);
    else below.wet = Math.min(100, below.wet + SOAK * dt);
  }
  function tend(field, dt) {
    field.wet = Math.max(0, field.wet - DRY * dt);
    if (field.wet >= LOW && field.wet <= HIGH) field.grown += GROW * dt;
    if (field.crow) field.grown -= (CROW_EATS + GROW) * dt;
    field.grown = clamp(field.grown, 0, 100);
  }
  function crows(s, want, fields, dt) {
    s.crowIn -= dt; s.wait = Math.max(0, s.wait - dt);
    if (s.crowIn <= 0) { s.crowIn = CROW_EVERY; pick(s.random, fields).crow = true; }
    var below = under(s);
    if (!want.zap || s.wait > 0 || s.water < ZAP_COST) return;
    s.wait = ZAP_WAIT; s.water -= ZAP_COST;
    if (below && below.crow) below.crow = false;
    else if (below && below.kind === "town") s.flood = Math.min(FLOOD, s.flood + 20);
  }
  function step(s, want, dt) {
    if (s.over) return;
    var fields = s.plots.filter(function (p) { return p.kind === "field"; });
    s.x = clamp(s.x + clamp(want.move, -1, 1) * SPEED * dt, 10, W - 10);
    rain(s, want, dt); crows(s, want, fields, dt);
    fields.forEach(function (f) { tend(f, dt); });
    s.left -= dt; s.won = fields.every(function (f) { return f.grown >= 100; });
    s.over = s.won || s.left <= 0 || s.flood >= FLOOD;
  }
  function score(s) {
    var grown = s.plots.reduce(function (sum, p) { return sum + p.grown; }, 0);
    return Math.max(0, Math.round(grown - s.flood + (s.won ? s.left * 5 : 0)));
  }
  return { start: start, step: step, score: score, under: under, LOW: LOW, HIGH: HIGH, W: W, ZAP_WAIT: ZAP_WAIT };
})();
