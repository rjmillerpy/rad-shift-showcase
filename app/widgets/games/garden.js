// A deckbuilder: hold the garden against ten weeds, adding a card after each.
var rules = (function () {
  // cut: damage. mulch: stops damage this turn. dew: energy. draw: cards. thorns: hurts attackers. rot: damage each turn. heal.
  var CARDS = {
    snip: { name: "Snip", cost: 1, cut: 6 }, mulch: { name: "Mulch", cost: 1, mulch: 5 }, hoe: { name: "Hoe", cost: 2, cut: 13 },
    trellis: { name: "Trellis", cost: 2, mulch: 13 }, nettle: { name: "Nettle", cost: 1, thorns: 3 }, compost: { name: "Compost", cost: 1, rot: 4 },
    drizzle: { name: "Drizzle", cost: 0, draw: 2, once: true }, sunbeam: { name: "Sunbeam", cost: 0, dew: 1, once: true }, shears: { name: "Shears", cost: 1, cut: 4, hits: 2 },
    tea: { name: "Mint Tea", cost: 1, heal: 5, once: true }, rake: { name: "Rake", cost: 1, cut: 5, draw: 1 }, hedge: { name: "Hedge", cost: 1, mulch: 6, thorns: 1 },
    bees: { name: "Bees", cost: 2, cut: 3, hits: 4 }, frost: { name: "Cold Snap", cost: 1, weak: 2, cut: 3 },
  };
  var POOL = ["hoe", "trellis", "nettle", "compost", "drizzle", "sunbeam", "shears", "tea", "rake", "hedge", "bees", "frost"];
  var WEEDS = [["Dandelion", 22, 5], ["Bindweed", 30, 6], ["Thistle", 36, 8], ["Dock", 44, 8], ["Horsetail", 46, 9], ["Bramble", 52, 9], ["Ragwort", 56, 10], ["Nutsedge", 60, 10], ["Hogweed", 66, 11], ["The Old Knot", 90, 12]];
  var HAND = 5, ENERGY = 3, HEALTH = 70, REST = 9;

  function start(seed) {
    var s = { random: rng(seed), deck: ["snip", "snip", "snip", "snip", "mulch", "mulch", "mulch", "mulch", "rake", "compost"], health: HEALTH, max: HEALTH, fight: 0, offers: null, over: false, won: false };
    meet(s);
    return s;
  }
  function meet(s) {
    var w = WEEDS[s.fight];
    s.weed = { name: w[0], hp: w[1], max: w[1], bite: w[2], rot: 0, weak: 0, grow: 0 };
    s.draw = shuffle(s.random, s.deck); s.hand = []; s.discard = []; s.thorns = 0; s.turn = 0;
    begin(s);
  }
  function take(s, n) {
    for (; n > 0; n--) {
      if (!s.draw.length) { s.draw = shuffle(s.random, s.discard); s.discard = []; }
      if (!s.draw.length) return;
      s.hand.push(s.draw.pop());
    }
  }
  // The weed shows what it will do next: bite, two small bites, or put down roots.
  function plan(s) {
    var kinds = s.turn % 3 === 2 ? ["grow", "bite"] : ["bite", "bite", "nibble"], kind = pick(s.random, kinds), bite = s.weed.bite + s.weed.grow;
    s.intent = kind === "grow" ? { kind: kind, text: "Puts down roots" } : kind === "nibble" ? { kind: kind, hits: 2, each: Math.ceil(bite * 0.55) } : { kind: kind, hits: 1, each: bite };
  }
  function begin(s) { s.energy = ENERGY; s.mulch = 0; take(s, HAND); plan(s); s.turn++; }
  function hurtOf(s) { return s.intent.hits ? Math.ceil(s.intent.each * (s.weed.weak > 0 ? 0.6 : 1)) * s.intent.hits : 0; }

  function canPlay(s, i) { return !s.over && !s.offers && i < s.hand.length && CARDS[s.hand[i]].cost <= s.energy; }
  function play(s, i) {
    if (!canPlay(s, i)) return false;
    var id = s.hand.splice(i, 1)[0], c = CARDS[id], w = s.weed;
    s.energy += (c.dew || 0) - c.cost; s.mulch += c.mulch || 0; s.thorns += c.thorns || 0;
    w.hp -= (c.cut || 0) * (c.hits || 1); w.rot += c.rot || 0; w.weak += c.weak || 0;
    s.health = Math.min(s.max, s.health + (c.heal || 0));
    if (!c.once) s.discard.push(id);
    take(s, c.draw || 0); settle(s);
    return true;
  }
  function settle(s) {
    if (s.health <= 0) { s.over = true; return; }
    if (s.weed.hp > 0) return;
    s.fight++; s.health = Math.min(s.max, s.health + REST);
    if (s.fight === WEEDS.length) { s.over = s.won = true; return; }
    s.offers = shuffle(s.random, POOL).slice(0, 3);
  }
  function endTurn(s) {
    if (s.over || s.offers) return;
    s.discard = s.discard.concat(s.hand); s.hand = [];
    s.weed.hp -= s.weed.rot; s.weed.rot = Math.max(0, s.weed.rot - 1);
    if (s.weed.hp > 0) {
      s.health -= Math.max(0, hurtOf(s) - s.mulch);
      s.weed.hp -= s.thorns * (s.intent.hits || 0);
      if (s.intent.kind === "grow") s.weed.grow += 2;
      s.weed.weak = Math.max(0, s.weed.weak - 1);
    }
    settle(s);
    if (!s.over && !s.offers) begin(s);
  }
  // Take an offered card, or none, and meet the next weed.
  function choose(s, id) {
    if (!s.offers || (id && s.offers.indexOf(id) < 0)) return false;
    if (id) s.deck = s.deck.concat(id);
    s.offers = null; meet(s);
    return true;
  }
  return { start: start, play: play, canPlay: canPlay, endTurn: endTurn, choose: choose, hurtOf: hurtOf, CARDS: CARDS, WEEDS: WEEDS };
})();
