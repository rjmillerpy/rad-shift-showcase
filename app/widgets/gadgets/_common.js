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

async function asJson(request) {
  var response;
  try { response = await request; } catch (error) { throw new Error("Couldn't reach the data source."); }
  if (response.status === 429) throw new Error("Too many requests. Try again in a minute.");
  if (!response.ok) throw new Error("The data source isn't answering (" + response.status + ").");
  return response.json();
}

function today() {
  var now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].join("-");
}

function ready() { document.body.setAttribute("data-ready", "yes"); }
