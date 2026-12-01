function $(id) { return document.getElementById(id); }

function el(tag, props) {
  var node = Object.assign(document.createElement(tag), props || {});
  for (var i = 2; i < arguments.length; i++) node.append(arguments[i]);
  return node;
}

function note(text) { $("note").textContent = text; }

// Saved for the signed-in viewer. Signed out, a gadget still works; it just forgets.
async function load(key, fallback) {
  try {
    var value = await radshift.storage.get(key);
    return value === undefined || value === null ? fallback : value;
  } catch (error) {
    note("Sign in to keep your changes.");
    return fallback;
  }
}

async function save(key, value) {
  try { await radshift.storage.set(key, value); } catch (error) { note("Not saved: " + error.message); }
}

// A data source that never answers is given up on. No retry: it would spend the source's limit.
var FETCH_TIMEOUT_MS = 10000;
function inTime() { return { signal: AbortSignal.timeout(FETCH_TIMEOUT_MS) }; }

async function asJson(request) {
  var response;
  try { response = await request; } catch (error) { throw new Error("Couldn't reach the data source."); }
  if (response.status === 429) throw new Error("Too many requests. Try again in a minute.");
  if (!response.ok) throw new Error("The data source isn't answering (" + response.status + ").");
  try { return await response.json(); } catch (error) { throw new Error("The data source's answer was cut short."); }
}

function today() {
  var now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].join("-");
}

function ready() { document.body.setAttribute("data-ready", "yes"); }
