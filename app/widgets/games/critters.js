// A creature battler: three critters, eight rivals. Frost beats moss, moss beats rust, rust beats frost.
var rules = (function () {
  var BEATS = { frost: "moss", moss: "rust", rust: "frost" };
  var CRITTERS = {
    Pilfrost: { type: "frost", hp: 46, hit: 11, speed: 8 }, Snoozle: { type: "frost", hp: 62, hit: 9, speed: 3 }, Icklewing: { type: "frost", hp: 38, hit: 13, speed: 11 },
    Bogbean: { type: "moss", hp: 58, hit: 9, speed: 5 }, Thicketeer: { type: "moss", hp: 48, hit: 12, speed: 6 }, Fernip: { type: "moss", hp: 40, hit: 11, speed: 10 },
    Clankett: { type: "rust", hp: 54, hit: 11, speed: 4 }, Tinmouse: { type: "rust", hp: 38, hit: 12, speed: 12 }, Oxidog: { type: "rust", hp: 48, hit: 11, speed: 7 },
  };
  var NAMES = Object.keys(CRITTERS), TEAM = 3, RIVALS = 8, STRONG = 1.6, POOR = 0.65, BREATHER = 0.6;
  // quick goes first; heavy hits harder but can miss; guard halves the next hit and mends a little.
  var MOVES = { quick: { power: 0.8, first: 1, sure: 1 }, heavy: { power: 1.45, first: 0, sure: 0.7 }, guard: { power: 0, first: 2, sure: 1 } };

  function make(name, level) {
    var c = CRITTERS[name], hp = Math.round(c.hp * (1 + 0.09 * level));
    return { name: name, type: c.type, hp: hp, max: hp, hit: c.hit * (1 + 0.09 * level), speed: c.speed, level: level, guard: false };
  }
  function start(seed) {
    var random = rng(seed), names = ["frost", "moss", "rust"].map(function (t) { return pick(random, NAMES.filter(function (n) { return CRITTERS[n].type === t; })); });
    var s = { random: random, team: names.map(function (n) { return make(n, 1); }), active: 0, round: 0, offer: null, log: [], over: false, won: false };
    meet(s);
    return s;
  }
  function meet(s) {
    var level = s.round, size = s.round < 2 ? 1 : s.round < 5 ? 2 : 3;
    s.rivals = shuffle(s.random, NAMES).slice(0, size).map(function (n) { return make(n, level); });
  }
  function edge(a, b) { return BEATS[a.type] === b.type ? STRONG : BEATS[b.type] === a.type ? POOR : 1; }

  function strike(s, from, to, name) {
    var move = MOVES[name];
    if (from.hp <= 0 || to.hp <= 0) return;
    if (name === "guard") { from.guard = true; from.hp = Math.min(from.max, from.hp + from.max * 0.08); s.log.push(from.name + " guards."); return; }
    if (s.random() > move.sure) { s.log.push(from.name + " misses."); return; }
    var hurt = from.hit * move.power * edge(from, to) * (0.9 + s.random() * 0.2) * (to.guard ? 0.5 : 1);
    to.hp = Math.max(0, to.hp - hurt); to.guard = false;
    s.log.push(from.name + " hits " + to.name + " for " + Math.round(hurt) + (edge(from, to) > 1 ? ", and it stings!" : "."));
  }
  function rivalMove(s) { var foe = s.rivals[0], mine = s.team[s.active]; return foe.hp < foe.max * 0.3 && s.random() < 0.3 ? "guard" : edge(foe, mine) < 1 && s.random() < 0.4 ? "quick" : s.random() < 0.55 ? "heavy" : "quick"; }

  function fight(s, name) {
    if (s.over || s.offer || s.team[s.active].hp <= 0) return;
    s.log = [];
    var mine = s.team[s.active], foe = s.rivals[0], theirs = rivalMove(s), lead = MOVES[name].first * 100 + mine.speed >= MOVES[theirs].first * 100 + foe.speed;
    if (lead) { strike(s, mine, foe, name); strike(s, foe, mine, theirs); } else { strike(s, foe, mine, theirs); strike(s, mine, foe, name); }
    settle(s);
  }
  // Swapping is free when your critter has fallen; otherwise the rival gets a hit in.
  function swap(s, i) {
    if (s.over || s.offer || i === s.active || !s.team[i] || s.team[i].hp <= 0) return false;
    var free = s.team[s.active].hp <= 0;
    s.log = ["Go, " + s.team[i].name + "!"]; s.active = i;
    if (!free) strike(s, s.rivals[0], s.team[i], "quick");
    settle(s);
    return true;
  }
  function settle(s) {
    if (s.rivals[0].hp <= 0) s.rivals = s.rivals.slice(1);
    if (s.team.every(function (c) { return c.hp <= 0; })) { s.over = true; return; }
    if (s.rivals.length) return;
    s.round++;
    if (s.round === RIVALS) { s.over = s.won = true; return; }
    s.offer = make(pick(s.random, NAMES), s.round);
  }
  // Level up and rest, swapping the newcomer in for team[i] if asked.
  function onward(s, i) {
    if (!s.offer) return false;
    s.team = s.team.map(function (c, at) {
      if (at === i) return s.offer;
      var next = make(c.name, c.level + 1);
      next.hp = Math.min(next.max, c.hp + next.max * BREATHER);
      return next;
    });
    s.offer = null; s.active = s.team.findIndex(function (c) { return c.hp > 0; }); meet(s); s.log = [];
    return true;
  }
  return { start: start, fight: fight, swap: swap, onward: onward, edge: edge, MOVES: MOVES, RIVALS: RIVALS, TEAM: TEAM };
})();
