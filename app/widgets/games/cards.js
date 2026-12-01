// Klondike (draw one), FreeCell and one-suit spider. A card is suit * 13 + rank, rank 0 the ace.
var rules = (function () {
  var RED = [false, true, true, false]; // clubs, diamonds, hearts, spades
  function suit(c) { return Math.floor(c / 13); }
  function rank(c) { return c % 13; }
  function red(c) { return RED[suit(c)]; }
  function last(list) { return list[list.length - 1]; }
  function deck(copies) { var out = []; for (var i = 0; i < 52 * copies; i++) out.push(i % 52); return out; }
  function empty(n) { var out = []; for (var i = 0; i < n; i++) out.push([]); return out; }

  function start(game, seed) {
    var spider = game === "spider", cards = shuffle(rng(seed), spider ? deck(2).map(function (c) { return 39 + c % 13; }) : deck(1));
    var s = { game: game, piles: empty(spider ? 10 : game === "freecell" ? 8 : 7), down: [], homes: empty(spider ? 0 : 4), cells: game === "freecell" ? [null, null, null, null] : [], stock: [], waste: [], sets: 0, moves: 0, won: false };
    if (game === "freecell") cards.forEach(function (c, i) { s.piles[i % 8].push(c); });
    if (game === "klondike") s.piles.forEach(function (p, i) { s.piles[i] = cards.splice(0, i + 1); });
    if (spider) s.piles.forEach(function (p, i) { s.piles[i] = cards.splice(0, i < 4 ? 6 : 5); });
    s.down = s.piles.map(function (p) { return game === "freecell" ? 0 : p.length - 1; });
    if (game !== "freecell") s.stock = cards;
    return s;
  }
  // Whether b may sit on a within a pile.
  function follows(s, a, b) { return rank(b) === rank(a) - 1 && (s.game === "spider" || red(a) !== red(b)); }
  function isRun(s, cards) { return cards.every(function (c, i) { return i === 0 || follows(s, cards[i - 1], c); }); }
  // FreeCell moves one card at a time, so a run needs free cells and empty piles to pass through.
  function longest(s, to) {
    if (s.game !== "freecell") return 52;
    var free = s.cells.filter(function (c) { return c === null; }).length, gaps = s.piles.filter(function (p, i) { return !p.length && i !== to; }).length;
    return (free + 1) * Math.pow(2, gaps);
  }
  // A place: { at: "pile", i, from } (from: index of the first card), or { at: "cell" | "waste" | "home", i }.
  function cardsAt(s, place) {
    if (place.at === "pile") return place.from < s.down[place.i] ? [] : s.piles[place.i].slice(place.from);
    if (place.at === "cell") return s.cells[place.i] === null ? [] : [s.cells[place.i]];
    var list = place.at === "waste" ? s.waste : s.homes[place.i];
    return list.length ? [last(list)] : [];
  }
  function fits(s, cards, to) {
    if (!cards.length || !isRun(s, cards)) return false;
    if (to.at === "cell") return cards.length === 1 && s.cells[to.i] === null;
    if (to.at === "home") return cards.length === 1 && suit(cards[0]) === to.i && rank(cards[0]) === s.homes[to.i].length;
    if (to.at !== "pile" || cards.length > longest(s, to.i)) return false;
    var pile = s.piles[to.i];
    if (!pile.length) return s.game !== "klondike" || rank(cards[0]) === 12;
    return follows(s, last(pile), cards[0]);
  }
  function lift(s, place, n) {
    if (place.at === "cell") s.cells[place.i] = null;
    else if (place.at === "waste") s.waste.pop();
    else if (place.at === "home") s.homes[place.i].pop();
    else { s.piles[place.i].length -= n; s.down[place.i] = Math.min(s.down[place.i], Math.max(0, s.piles[place.i].length - 1)); }
  }
  function move(s, from, to) {
    var cards = cardsAt(s, from), same = from.at === to.at && from.i === to.i;
    if (same || !fits(s, cards, to)) return false;
    lift(s, from, cards.length);
    if (to.at === "cell") s.cells[to.i] = cards[0];
    else if (to.at === "home") s.homes[to.i].push(cards[0]);
    else s.piles[to.i] = s.piles[to.i].concat(cards);
    s.moves++; clearSets(s);
    s.won = s.game === "spider" ? s.sets === 8 : s.homes.every(function (h) { return h.length === 13; });
    return true;
  }
  // Spider: a full king-to-ace run leaves the table.
  function clearSets(s) {
    if (s.game !== "spider") return;
    s.piles.forEach(function (p, i) {
      var run = p.slice(-13);
      if (run.length < 13 || p.length - 13 < s.down[i] || rank(run[0]) !== 12 || !isRun(s, run)) return;
      lift(s, { at: "pile", i: i }, 13); s.sets++;
    });
  }
  function canDeal(s) { return s.game === "spider" ? s.stock.length > 0 && s.piles.every(function (p) { return p.length; }) : s.game === "klondike" && s.stock.length + s.waste.length > 0; }
  function deal(s) {
    if (!canDeal(s)) return false;
    s.moves++;
    if (s.game === "spider") { s.piles.forEach(function (p) { p.push(s.stock.pop()); }); clearSets(s); s.won = s.sets === 8; }
    else if (s.stock.length) s.waste.push(s.stock.pop());
    else { s.stock = s.waste.reverse(); s.waste = []; }
    return true;
  }
  function copy(s) { return JSON.parse(JSON.stringify(s)); }
  return { start: start, move: move, deal: deal, canDeal: canDeal, fits: fits, cardsAt: cardsAt, copy: copy, suit: suit, rank: rank, red: red };
})();
