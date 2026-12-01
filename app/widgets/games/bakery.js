// Mix, proof, bake, serve, before dawn. Dough doesn't wait and neither do customers.
var rules = (function () {
  var BREADS = { roll: { proof: 6, bake: 5, pay: 8 }, loaf: { proof: 10, bake: 8, pay: 14 }, brioche: { proof: 14, bake: 6, pay: 20 } };
  var WINDOW = 5, SHIFT = 120, PATIENCE = 60, ORDER_EVERY = 8, MAX_ORDERS = 4, SHELVES = 4, OVENS = 2, HEARTS = 3;

  function start(seed) {
    var s = { random: rng(seed), shelves: [], ovens: [], rack: [], orders: [], earned: 0, served: 0, hearts: HEARTS, left: SHIFT, orderIn: 0, over: false };
    for (var i = 0; i < SHELVES; i++) s.shelves.push(null);
    for (var j = 0; j < OVENS; j++) s.ovens.push(null);
    return s;
  }
  // raw, then ready for WINDOW seconds, then over.
  function stage(item, where) {
    var due = BREADS[item.bread][where === "shelf" ? "proof" : "bake"];
    return item.time < due ? "raw" : item.time < due + WINDOW ? "ready" : "over";
  }
  function mix(s, bread) {
    var free = s.shelves.indexOf(null);
    if (s.over || free < 0) return false;
    s.shelves[free] = { bread: bread, time: 0, flaws: 0 };
    return true;
  }
  // To an oven. Dough moved early or late comes out with a flaw.
  function bake(s, i) {
    var dough = s.shelves[i], free = s.ovens.indexOf(null);
    if (s.over || !dough || free < 0) return false;
    s.ovens[free] = { bread: dough.bread, time: 0, flaws: stage(dough, "shelf") === "ready" ? 0 : 1 };
    s.shelves[i] = null;
    return true;
  }
  // Out of the oven: to the waiting customer, or the rack, or the bin if it's burnt.
  function serve(s, i) {
    var item = s.ovens[i];
    if (s.over || !item) return false;
    s.ovens[i] = null;
    var flaws = item.flaws + (stage(item, "oven") === "ready" ? 0 : 1);
    if (flaws < 2) { s.rack.push({ bread: item.bread, flaws: flaws }); fill(s); }
    return true;
  }
  function fill(s) {
    s.orders = s.orders.filter(function (order) {
      var at = s.rack.findIndex(function (r) { return r.bread === order.bread; });
      if (at < 0) return true;
      var bread = s.rack.splice(at, 1)[0], pay = BREADS[bread.bread].pay;
      s.earned += bread.flaws ? Math.floor(pay / 2) : pay; s.served++;
      return false;
    });
  }
  function step(s, dt) {
    if (s.over) return;
    s.shelves.concat(s.ovens).forEach(function (item) { if (item) item.time += dt; });
    s.orders.forEach(function (o) { o.left -= dt; });
    var waiting = s.orders.filter(function (o) { return o.left > 0; });
    s.hearts -= s.orders.length - waiting.length; s.orders = waiting;
    s.orderIn -= dt;
    if (s.orderIn <= 0 && s.orders.length < MAX_ORDERS) { s.orders.push({ bread: pick(s.random, Object.keys(BREADS)), left: PATIENCE }); s.orderIn = ORDER_EVERY; fill(s); }
    s.left -= dt; s.over = s.left <= 0 || s.hearts <= 0;
  }
  return { start: start, step: step, mix: mix, bake: bake, serve: serve, stage: stage, BREADS: BREADS, PATIENCE: PATIENCE };
})();
