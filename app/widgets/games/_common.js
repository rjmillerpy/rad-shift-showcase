var TICK = 1 / 60, MAX_CATCH_UP = 0.1; // seconds
var calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

// A small seeded generator (mulberry32): the same seed always gives the same game.
function rng(seed) {
  var s = seed >>> 0;
  return function () {
    s = (s + 0x6d2b79f5) >>> 0;
    var t = Math.imul(s ^ (s >>> 15), s | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function below(random, n) { return Math.floor(random() * n); }
function pick(random, list) { return list[below(random, list.length)]; }
function clamp(v, low, high) { return Math.max(low, Math.min(high, v)); }

function shuffle(random, list) {
  var out = list.slice();
  for (var i = out.length - 1; i > 0; i--) {
    var j = below(random, i + 1), held = out[i];
    out[i] = out[j]; out[j] = held;
  }
  return out;
}

// The same number for everyone, all day (UTC).
function daySeed() { return Math.floor(Date.now() / 86400000); }
function anySeed() { return Math.floor(Math.random() * 1e9); }

// Keys, the on-screen pad (buttons with data-hold) and one pointer, as plain state.
var input = { keys: {}, pointer: null };
var KEY_NAMES = { ArrowLeft: "left", a: "left", ArrowRight: "right", d: "right", ArrowUp: "up", w: "up", ArrowDown: "down", s: "down", " ": "act" };

function listen(canvas) {
  addEventListener("keydown", function (event) {
    var name = KEY_NAMES[event.key];
    var typing = /^(INPUT|SELECT)$/.test(event.target.tagName), pressing = name === "act" && event.target.tagName === "BUTTON";
    if (!name || typing || pressing) return;
    input.keys[name] = true; event.preventDefault();
  });
  addEventListener("keyup", function (event) { input.keys[KEY_NAMES[event.key]] = false; });
  addEventListener("blur", function () { input.keys = {}; });
  document.querySelectorAll("[data-hold]").forEach(function (button) {
    var name = button.dataset.hold;
    button.addEventListener("pointerdown", function () { input.keys[name] = true; });
    ["pointerup", "pointerleave", "pointercancel"].forEach(function (type) {
      button.addEventListener(type, function () { input.keys[name] = false; });
    });
  });
  function at(event) {
    var box = canvas.getBoundingClientRect();
    input.pointer = { x: (event.clientX - box.left) * canvas.width / box.width, y: (event.clientY - box.top) * canvas.height / box.height };
  }
  canvas.addEventListener("pointerdown", at);
  canvas.addEventListener("pointermove", function (event) { if (input.pointer) at(event); });
  ["pointerup", "pointerleave", "pointercancel"].forEach(function (type) {
    canvas.addEventListener(type, function () { input.pointer = null; });
  });
}

// Runs step() 60 times a second while the page is visible, and draw() once a frame.
function run(step, draw) {
  var last = null, owed = 0;
  function frame(now) {
    if (last !== null && !document.hidden) owed += Math.min(MAX_CATCH_UP, (now - last) / 1000);
    last = now;
    while (owed >= TICK) { step(TICK); owed -= TICK; }
    draw();
    requestAnimationFrame(frame);
  }
  requestAnimationFrame(frame);
}

function disc(ctx, x, y, r, color) { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(x, y, Math.max(0, r), 0, 7); ctx.fill(); }
function box(ctx, x, y, w, h, color) { ctx.fillStyle = color; ctx.fillRect(x, y, w, h); }
function words(ctx, text, x, y, color, size) {
  ctx.fillStyle = color; ctx.font = (size || 14) + "px system-ui, sans-serif"; ctx.textAlign = "center"; ctx.fillText(text, x, y);
}

// A saved best score, shown in #best. keepBest(n) saves n if it beats it.
var bestScore = 0;
async function showBest() { bestScore = await load("best", 0); $("best").textContent = bestScore; }
function keepBest(score) {
  if (score <= bestScore) return;
  bestScore = score; $("best").textContent = score; void save("best", score);
}
