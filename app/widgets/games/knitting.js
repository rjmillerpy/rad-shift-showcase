// Knit flat from a chart. A chart shows the right side, so wrong-side rows are worked
// from its left edge with knit and purl swapped. That is the puzzle.
var rules = (function () {
  var PATTERNS = [
    { name: "Garter scarf", rows: ["KKKKKK", "PPPPPP", "KKKKKK", "PPPPPP"] },
    { name: "Ribbed cuff", rows: ["KKPPKKPP", "KKPPKKPP", "KKPPKKPP", "KKPPKKPP"] },
    { name: "Moss cowl", rows: ["KPKPKPKP", "PKPKPKPK", "KPKPKPKP", "PKPKPKPK"] },
    { name: "Basket blanket", rows: ["KKKPPPKKK", "KKKPPPKKK", "PPPKKKPPP", "PPPKKKPPP", "KKKPPPKKK", "KKKPPPKKK"] },
    { name: "Heart square", rows: ["KKKKPKKKK", "KKKPPPKKK", "KKPPPPPKK", "KPPPPPPPK", "KPPPPPPPK", "KKPPKPPKK"] },
  ];
  var SWAP = { K: "P", P: "K" }, DROPS = 5;

  // rows[0] is the bottom row of the chart, worked first, on the right side.
  function start(level) { return { pattern: PATTERNS[level], level: level, row: 0, done: 0, drops: 0, best: 0, streak: 0, over: false, won: false }; }
  function wrongSide(s) { return s.row % 2 === 1; }
  // Right-side rows are worked from the chart's right edge; wrong-side rows from its left.
  function column(s) { var n = s.pattern.rows[s.row].length; return wrongSide(s) ? s.done : n - 1 - s.done; }
  function expected(s) { var mark = s.pattern.rows[s.row][column(s)]; return wrongSide(s) ? SWAP[mark] : mark; }

  function work(s, stitch) {
    if (s.over) return false;
    if (stitch !== expected(s)) { s.drops++; s.streak = 0; s.over = s.drops >= DROPS; return false; }
    s.streak++; s.best = Math.max(s.best, s.streak); s.done++;
    if (s.done === s.pattern.rows[s.row].length) { s.row++; s.done = 0; }
    if (s.row === s.pattern.rows.length) { s.over = s.won = true; }
    return true;
  }
  function worked(s, row, col) {
    if (row !== s.row) return row < s.row;
    return wrongSide(s) ? col < s.done : col > s.pattern.rows[row].length - 1 - s.done;
  }
  function score(s) { return s.won ? Math.max(0, 100 - s.drops * 15) : 0; }
  return { start: start, work: work, expected: expected, wrongSide: wrongSide, column: column, worked: worked, score: score, PATTERNS: PATTERNS, LEVELS: PATTERNS.length, DROPS: DROPS };
})();
