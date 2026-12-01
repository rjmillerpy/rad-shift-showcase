// A roguelike made of a feed: every post is a room. There is a bottom. Reach it.
var rules = (function () {
  var DEPTH = 30, HEALTH = 30, FOCUS = 10, SCROLL_COST = 1;
  var POSTS = {
    beast: ["A Hot Take blocks the way", "A Reply Guy lurks", "An Engagement Bait snaps at you", "A Thread (1/94) uncoils"],
    gift: ["A genuinely useful tip", "A photo of someone's dog", "A recipe with no life story"],
    rest: ["A quiet sunset", "Four minutes of rain sounds"],
    trap: ["YOU WON'T BELIEVE what's in here", "Free armor, just click"],
    boss: ["The Algorithm, in person"],
  };
  var ODDS = ["beast", "beast", "beast", "beast", "gift", "gift", "rest", "trap", "trap"];

  function post(random, depth) {
    var kind = depth === DEPTH ? "boss" : pick(random, ODDS), power = Math.round(3 + depth * 0.28 + random() * 2);
    // Beasts and bait can look alike from a distance: a blurred post hides what it is.
    return { kind: kind, text: pick(random, POSTS[kind]), power: kind === "boss" ? 15 : power, hp: kind === "boss" ? 42 : 6 + depth * 0.6, blurred: depth < DEPTH && random() < 0.3 };
  }
  function start(seed) {
    var random = rng(seed);
    return { random: random, depth: 1, health: HEALTH, max: HEALTH, focus: FOCUS, attack: 5, armor: 0, gems: 0, post: post(random, 1), log: "You open the app.", over: false, won: false };
  }
  function down(s) {
    if (s.health <= 0) { s.over = true; return; }
    if (s.depth === DEPTH) { s.over = s.won = true; return; }
    s.depth++; s.post = post(s.random, s.depth);
    if (s.depth % 5 === 0) s.focus = Math.min(FOCUS, s.focus + 3);
  }
  // Trade blows until one of you drops.
  function battle(s) {
    var rounds = Math.ceil(s.post.hp / s.attack), hurt = Math.max(1, s.post.power - s.armor) * Math.max(1, rounds - 1);
    s.health -= hurt; s.gems += 2 + Math.floor(s.depth / 6);
    s.log = "You win, for " + hurt + " damage.";
  }
  var ENGAGE = {
    beast: battle, boss: battle,
    gift: function (s) { if (s.random() < 0.5) { s.attack += 1.5; s.log = "Sharper wits: attack up."; } else { s.armor += 1; s.log = "Thicker skin: armor up."; } },
    rest: function (s) { s.health = Math.min(s.max, s.health + 9); s.log = "You breathe. +9 health."; },
    trap: function (s) { var hurt = Math.ceil(s.post.power * 0.9); s.health -= hurt; s.focus = Math.max(0, s.focus - 1); s.log = "It was bait. " + hurt + " damage."; },
  };
  function engage(s) { if (s.over) return; ENGAGE[s.post.kind](s); down(s); }
  // Looking costs nothing but focus, and tells you what a blurred post is.
  function canPeek(s) { return !s.over && s.post.blurred && s.focus > 0; }
  function peek(s) { if (!canPeek(s)) return; s.focus--; s.post.blurred = false; s.log = "You look twice."; }
  function canScroll(s) { return !s.over && s.focus >= SCROLL_COST && s.post.kind !== "boss"; }
  function scroll(s) { if (!canScroll(s)) return; s.focus -= SCROLL_COST; s.log = "You scroll past."; down(s); }
  var SHOP = { wits: { cost: 6, text: "Wits +2", use: function (s) { s.attack += 2; } }, skin: { cost: 6, text: "Armor +1", use: function (s) { s.armor += 1; } }, snack: { cost: 4, text: "Snack +10 ❤", use: function (s) { s.health = Math.min(s.max, s.health + 10); } } };
  function buy(s, id) { var item = SHOP[id]; if (s.over || s.gems < item.cost) return false; s.gems -= item.cost; item.use(s); s.log = item.text + "."; return true; }
  return { start: start, engage: engage, peek: peek, canPeek: canPeek, scroll: scroll, canScroll: canScroll, buy: buy, SHOP: SHOP, DEPTH: DEPTH, score: function (s) { return s.won ? DEPTH + Math.max(0, Math.round(s.health)) : s.depth - 1; } };
})();
