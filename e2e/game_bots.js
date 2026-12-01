// Players for the games in app/widgets/games, used by test_games.py. Each takes a seed and
// whether to play well, plays one game with the game's own rules, and returns its result.
var bots = (function () {
  var DT = 1 / 60, MAX_STEPS = 60 * 200;

  function runFor(s, think) {
    for (var i = 0; i < MAX_STEPS && !s.over; i++) rules.step(s, think(i), DT);
    return s;
  }

  function sock(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed + 1);
    for (var i = 0; i < 60 * 60 && !s.over; i++) {
      var next = s.things.find(function (t) { return t.x + rules.KINDS[t.kind].w > s.x + rules.SOCK_X; });
      var near = next && next.x - s.x - rules.SOCK_X < s.speed * 0.2 + rules.SOCK_W, bird = near && next.kind === "bird";
      rules.step(s, skilled ? { up: near && !bird, down: bird } : { up: dice() < 0.02, down: dice() < 0.02 }, DT);
    }
    return { won: !s.over, score: rules.score(s) };
  }

  function sewing(seed, skilled) {
    var s = rules.start(seed, seed % rules.LEVELS), dice = rng(seed + 1);
    runFor(s, function () { return { steer: skilled ? (s.line(s.y + 4) - s.x) / 6 : dice() * 2 - 1, fast: false }; });
    return { won: rules.score(s) >= rules.PASS, score: rules.score(s) };
  }

  // Heads for a point, braking, and round the planet when it is in the way.
  function fly(ship, goal) {
    var P = rules.PLANET, gx = goal.x - ship.x, gy = goal.y - ship.y, d = Math.hypot(gx, gy) || 1, x = gx / d * 90 - ship.vx, y = gy / d * 90 - ship.vy;
    var px = ship.x - P.x, py = ship.y - P.y, pd = Math.hypot(px, py), push = Math.max(0, 95 - pd) * 6;
    var turn = px * gy - py * gx > 0 ? 1 : -1;
    x += px / pd * push - turn * py / pd * push * 0.8; y += py / pd * push + turn * px / pd * push * 0.8;
    var n = Math.hypot(x, y) || 1;
    return { x: x / n, y: y / n };
  }
  function comet(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed + 1), angle = 0;
    runFor(s, function (i) {
      if (!skilled) { if (i % 30 === 0) angle = dice() * 6.28; return { x: Math.cos(angle), y: Math.sin(angle) }; }
      if (s.tow) return fly(s.ship, { x: rules.DEPOT.x + (rules.DEPOT.x - s.tow.x) * 0.4, y: rules.DEPOT.y + (rules.DEPOT.y - s.tow.y) * 0.4 });
      return fly(s.ship, s.junk.reduce(function (a, b) { return rules.distance(a, s.ship) < rules.distance(b, s.ship) ? a : b; }));
    });
    return { won: s.won, score: rules.score(s) };
  }

  function thunder(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed + 1), move = 0, refill = false, tending = null;
    runFor(s, function (i) {
      if (!skilled) { if (i % 40 === 0) move = dice() * 2 - 1; return { move: move, rain: dice() < 0.3, zap: dice() < 0.02 }; }
      refill = refill ? s.water < 98 : s.water < 18;
      var fields = s.plots.filter(function (p) { return p.kind === "field" && p.grown < 100; });
      var crow = s.plots.find(function (p) { return p.crow; }), dry = fields.slice().sort(function (a, b) { return a.wet - b.wet; })[0];
      if (!tending || tending.wet > 66 || tending.grown >= 100) tending = dry;
      var goal = refill ? s.plots[0] : crow || tending;
      if (!goal) return { move: 0 };
      var here = rules.under(s) === goal;
      return { move: (goal.x - s.x) / 20, rain: here && goal.kind === "field" && goal.wet < rules.HIGH - 4, zap: here && goal.crow };
    });
    return { won: s.won, score: rules.score(s) };
  }

  function bakery(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed + 1);
    for (var i = 0; i < MAX_STEPS && !s.over; i++) {
      if (!skilled && dice() < 0.02) { rules.mix(s, pick(dice, Object.keys(rules.BREADS))); rules.bake(s, below(dice, 4)); rules.serve(s, below(dice, 2)); }
      if (skilled && i % 20 === 0) bakeWell(s);
      rules.step(s, DT);
    }
    return { won: s.hearts > 0, score: s.earned };
  }
  function bakeWell(s) {
    s.ovens.forEach(function (o, i) { if (o && rules.stage(o, "oven") === "ready") rules.serve(s, i); });
    s.shelves.forEach(function (d, i) { if (d && rules.stage(d, "shelf") !== "raw") rules.bake(s, i); });
    var making = s.shelves.concat(s.ovens, s.rack).filter(Boolean).map(function (d) { return d.bread; });
    s.orders.forEach(function (o) { var at = making.indexOf(o.bread); if (at >= 0) making.splice(at, 1); else if (s.shelves.concat(s.ovens).filter(Boolean).length < 4) rules.mix(s, o.bread); });
  }

  function train(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed + 1), kinds = Object.keys(rules.GUNS);
    var plan = [[0, 0, "bolt"], [1, 1, "mortar"], [1, 0, "mortar"], [0, 1, "bolt"], [3, 0, "mortar"], [3, 1, "mortar"], [2, 0, "bolt"], [2, 1, "bolt"], [4, 0, "bolt"], [4, 1, "bolt"]];
    for (var i = 0; i < 60 * 900 && !s.over; i++) {
      if (!skilled && i % 600 === 0) rules.build(s, below(dice, 2), 0, pick(dice, kinds));
      if (skilled && i % 10 === 0) { var next = plan.find(function (p) { return !s.cars[p[0]].guns[p[1]] && s.cars[p[0]].hp > 0; }) || plan.find(function (p) { return s.cars[p[0]].hp > 0 && rules.cost(s, p[0], p[1], p[2]) < Infinity; }); if (next) rules.build(s, next[0], next[1], next[2]); }
      if (!s.fighting) rules.nextWave(s);
      rules.step(s, DT);
    }
    return { won: s.won, score: s.won ? rules.WAVES : s.wave - 1 };
  }

  function knitting(seed, skilled) {
    var s = rules.start(seed % rules.LEVELS), dice = rng(seed);
    while (!s.over) rules.work(s, skilled ? rules.expected(s) : pick(dice, ["K", "P"]));
    return { won: s.won, score: rules.score(s) };
  }

  function crochet(seed, skilled) {
    var s = rules.start(seed % rules.LEVELS), dice = rng(seed);
    for (var i = 0; i < 400 && !s.over; i++) {
      if (skilled) even(s); else rules.work(s, pick(dice, ["sc", "inc", "dec"]));
    }
    return { won: s.won, score: rules.score(s) };
  }
  // Works one round with its shapings spread as evenly as they can be.
  function even(s) {
    var change = rules.target(s) - s.below, shape = change > 0 ? "inc" : "dec", n = Math.abs(change), stitches = change > 0 ? s.below : s.below - n, done = 0;
    for (var i = 0; i < stitches; i++) { var due = Math.floor((i + 1) * n / stitches) > done; if (due) done++; rules.work(s, due ? shape : "sc"); }
  }

  function lamplighter(seed, skilled) {
    var s = rules.start(seed, seed % rules.LEVELS), before = s.won;
    if (skilled) rules.reveal(s);
    return { won: !before && s.won, score: s.won ? 1 : 0 };
  }

  function heist(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed), path = skilled ? rules.solve(s.level) : [];
    path.forEach(function (name) { rules.move(s, name); });
    for (var i = 0; i < 200 && !s.over; i++) rules.move(s, pick(dice, ["up", "down", "left", "right"]));
    return { won: s.won && (!skilled || s.time === s.par), score: s.won ? 1 : 0 };
  }

  function tidepool(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed);
    while (!s.over) {
      var act = null;
      if (skilled) {
        // The kind furthest from the middle of its band, for its size.
        var worst = rules.KINDS.map(function (k) { var b = rules.BAND[k], mid = (b[0] + b[1]) / 2; return { kind: k, off: (s.pool[k] - mid) / (b[1] - b[0]) }; }).sort(function (a, b) { return Math.abs(b.off) - Math.abs(a.off); })[0];
        if (Math.abs(worst.off) > 0.42 && rules.canNudge(s)) act = { kind: worst.kind, sign: worst.off > 0 ? -1 : 1 };
      } else act = { kind: pick(dice, rules.KINDS), sign: dice() < 0.5 ? 1 : -1 };
      rules.tide(s, act);
    }
    return { won: s.won, score: rules.score(s) };
  }

  function garden(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed);
    for (var i = 0; i < 3000 && !s.over; i++) {
      if (s.offers) rules.choose(s, skilled ? bestOffer(s) : pick(dice, s.offers));
      else { var at = skilled ? bestCard(s) : below(dice, s.hand.length + 1); if (at < 0 || !rules.play(s, at)) rules.endTurn(s); }
    }
    return { won: s.won, score: s.fight };
  }
  var LIKED = ["bees", "nettle", "hedge", "hoe", "trellis", "shears", "compost", "rake", "sunbeam", "drizzle", "frost", "tea"];
  function bestOffer(s) { return LIKED.find(function (id) { return s.offers.indexOf(id) >= 0; }); }
  function bestCard(s) {
    var need = rules.hurtOf(s) - s.mulch, best = -1, top = 0;
    s.hand.forEach(function (id, i) {
      if (!rules.canPlay(s, i)) return;
      var c = rules.CARDS[id], cut = (c.cut || 0) * (c.hits || 1), kill = cut >= s.weed.hp ? 100 : 0;
      var worth = kill + cut + Math.min(Math.max(0, need), c.mulch || 0) * 1.3 + (c.thorns || 0) * 3.5 + (c.rot || 0) * 2.2 + (c.draw || 0) * 4 + (c.dew || 0) * 6 + (c.weak && need > 0 ? need * 0.4 : 0) + Math.min(s.max - s.health, c.heal || 0);
      worth /= c.cost || 0.5;
      if (worth > top) { top = worth; best = i; }
    });
    return best;
  }

  function critters(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed);
    for (var i = 0; i < 2000 && !s.over; i++) {
      if (s.offer) rules.onward(s, -1);
      else if (s.team[s.active].hp <= 0 || skilled) battle(s, dice, skilled); else rules.fight(s, pick(dice, ["quick", "heavy", "guard"]));
    }
    return { won: s.won, score: s.round };
  }
  function battle(s, dice, skilled) {
    var foe = s.rivals[0], me = s.team[s.active], alive = [0, 1, 2].filter(function (i) { return s.team[i].hp > 0; });
    var best = skilled ? alive.slice().sort(function (a, b) { return rules.edge(s.team[b], foe) - rules.edge(s.team[a], foe) || s.team[b].hp - s.team[a].hp; })[0] : pick(dice, alive);
    if (me.hp <= 0 || (rules.edge(me, foe) < 1 && rules.edge(s.team[best], foe) > 1)) { if (rules.swap(s, best)) return; }
    rules.fight(s, foe.hp < me.hit * 0.8 * rules.edge(me, foe) ? "quick" : "heavy");
  }

  function dungeon(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed);
    for (var i = 0; i < 400 && !s.over; i++) {
      if (!skilled) { rules[pick(dice, ["engage", "peek", "scroll"])](s); continue; }
      if (s.health < 16 && rules.buy(s, "snack")) continue;
      if (rules.buy(s, s.armor * 2 < s.attack - 4 ? "skin" : "wits")) continue;
      if (rules.canPeek(s)) { rules.peek(s); continue; }
      var p = s.post, hurt = Math.max(1, p.power - s.armor) * Math.max(1, Math.ceil(p.hp / s.attack) - 1);
      var avoid = p.kind === "trap" || (p.kind === "beast" && hurt > Math.max(4, s.health * 0.35));
      rules[avoid && rules.canScroll(s) ? "scroll" : "engage"](s);
    }
    return { won: s.won, score: rules.score(s) };
  }

  function slop(seed, skilled) {
    var s = rules.start(seed), dice = rng(seed);
    while (!s.over) rules.judge(s, skilled ? s.posts[s.at].slop : dice() < 0.5);
    return { won: s.right === rules.ROUND, score: rules.score(s) };
  }

  return { sock: sock, sewing: sewing, comet: comet, thunder: thunder, bakery: bakery, train: train, knitting: knitting, crochet: crochet, lamplighter: lamplighter, heist: heist, tidepool: tidepool, garden: garden, critters: critters, dungeon: dungeon, slop: slop };
})();
