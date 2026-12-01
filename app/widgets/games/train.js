// Hold the train through ten waves. Guns sit on the cars; raiders ride up from either side.
var rules = (function () {
  var CARS = 5, LANES = 2, FAR = 100, GUNS = { bolt: { cost: 30, damage: 9, every: 0.5, range: 70, reach: 0 }, mortar: { cost: 50, damage: 16, every: 1.4, range: 90, reach: 1 }, frost: { cost: 40, damage: 2, every: 0.6, range: 60, reach: 1, slow: 1.2 } };
  var RAIDERS = { scout: { hp: 22, speed: 11, bite: 6, pay: 5 }, brute: { hp: 75, speed: 6, bite: 18, pay: 12 }, swarm: { hp: 10, speed: 16, bite: 3, pay: 3 } };
  var WAVES = 10, START_CASH = 100, CAR_HP = 60, MAX_LEVEL = 3, BETWEEN = 1.1;

  function start(seed) {
    var cars = [];
    for (var i = 0; i < CARS; i++) cars.push({ hp: CAR_HP, guns: [null, null] });
    return { random: rng(seed), cars: cars, raiders: [], queue: [], wave: 0, cash: START_CASH, spawnIn: 0, fighting: false, over: false, won: false, shots: [] };
  }
  function cost(s, car, lane, kind) {
    var gun = s.cars[car].guns[lane];
    return gun ? (gun.level >= MAX_LEVEL ? Infinity : GUNS[gun.kind].cost * (gun.level + 1) * 0.75) : GUNS[kind].cost;
  }
  // Puts a gun on an empty mount, or improves the one there.
  function build(s, car, lane, kind) {
    var price = cost(s, car, lane, kind), gun = s.cars[car].guns[lane];
    if (s.over || s.cars[car].hp <= 0 || price > s.cash) return false;
    s.cash -= price;
    if (gun) gun.level++; else s.cars[car].guns[lane] = { kind: kind, level: 1, wait: 0 };
    return true;
  }
  function nextWave(s) {
    if (s.over || s.fighting) return false;
    s.wave++; s.fighting = true; s.spawnIn = 0;
    var kinds = s.wave < 3 ? ["scout"] : s.wave < 5 ? ["scout", "swarm"] : ["scout", "swarm", "brute"], strength = 1 + s.wave * 0.16;
    for (var i = 0; i < 3 + s.wave * 2; i++) {
      var kind = pick(s.random, kinds);
      s.queue.push({ kind: kind, car: below(s.random, CARS), lane: below(s.random, LANES), far: FAR, hp: RAIDERS[kind].hp * strength, slow: 0 });
    }
    return true;
  }
  function inReach(raider, car, lane, gun) { return raider.lane === lane && Math.abs(raider.car - car) <= gun.reach && raider.far <= gun.range; }

  function fire(s, car, lane, mount, dt) {
    var gun = GUNS[mount.kind];
    mount.wait -= dt;
    if (mount.wait > 0) return;
    var near = s.raiders.filter(function (r) { return r.hp > 0 && inReach(r, car, lane, gun); }).sort(function (a, b) { return a.far - b.far; });
    if (!near.length) return;
    mount.wait = gun.every;
    var hit = mount.kind === "bolt" ? near.slice(0, 1) : near.filter(function (r) { return Math.abs(r.far - near[0].far) < 15; });
    hit.forEach(function (r) { r.hp -= gun.damage * (0.6 + 0.4 * mount.level); if (gun.slow) r.slow = gun.slow; });
    s.shots.push({ car: car, lane: lane, to: near[0].car, far: near[0].far, left: 0.1 });
  }
  function advance(s, dt) {
    s.raiders.forEach(function (r) { r.slow = Math.max(0, r.slow - dt); r.far -= RAIDERS[r.kind].speed * (r.slow > 0 ? 0.45 : 1) * dt; });
    s.raiders.forEach(function (r) { if (r.far <= 0 && r.hp > 0) { s.cars[r.car].hp = Math.max(0, s.cars[r.car].hp - RAIDERS[r.kind].bite); r.gone = true; } });
    s.raiders.forEach(function (r) { if (r.hp <= 0) s.cash += RAIDERS[r.kind].pay; });
    s.raiders = s.raiders.filter(function (r) { return r.hp > 0 && !r.gone; });
  }
  function step(s, dt) {
    s.shots = s.shots.filter(function (shot) { shot.left -= dt; return shot.left > 0; });
    if (s.over || !s.fighting) return;
    s.spawnIn -= dt;
    if (s.spawnIn <= 0 && s.queue.length) { s.raiders.push(s.queue.shift()); s.spawnIn = Math.max(0.4, BETWEEN - s.wave * 0.06); }
    s.cars.forEach(function (car, c) { car.guns.forEach(function (g, lane) { if (g && car.hp > 0) fire(s, c, lane, g, dt); }); });
    advance(s, dt);
    if (s.cars[0].hp <= 0 || s.cars.filter(function (c) { return c.hp > 0; }).length < 3) s.over = true;
    if (!s.over && !s.queue.length && !s.raiders.length) { s.fighting = false; s.cash += 15 + s.wave * 4; if (s.wave >= WAVES) { s.over = true; s.won = true; } }
  }
  return { start: start, step: step, build: build, cost: cost, nextWave: nextWave, GUNS: GUNS, CARS: CARS, CAR_HP: CAR_HP, WAVES: WAVES, FAR: FAR, MAX_LEVEL: MAX_LEVEL };
})();
