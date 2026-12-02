/* RadShift widget SDK, added to every rendered widget (app/widgets/views.py).
 *
 *   await radshift.storage.set("best", 42);
 *   const best = await radshift.storage.get("best");   // undefined if never set
 *   await radshift.storage.remove("best");
 *   const keys = await radshift.storage.keys();
 *
 * Values are any JSON, saved for the signed-in viewer, per widget (100 keys,
 * 10 KB each). The widget runs in a sandboxed iframe with no storage of its
 * own, so each call asks the page around it, which saves through the API.
 */
(function () {
  "use strict";
  var REQUEST = "radshift:storage";
  var RESULT = "radshift:storage:result";
  var TIMEOUT_MS = 10000;
  var nextId = 0;

  // Each call gets its own MessageChannel: the request goes to the page with
  // one end of it, and the answer comes back on the other end, which only
  // this call holds. No other window can answer, and the page never has to
  // name this frame's origin (opaque in the sandbox) to reply.
  function call(op, key, value) {
    return new Promise(function (resolve, reject) {
      var id = ++nextId;
      var channel = new MessageChannel();
      var timer = setTimeout(function () {
        channel.port1.close();
        reject(new Error("radshift.storage: no answer from the page"));
      }, TIMEOUT_MS);
      channel.port1.onmessage = function (event) {
        var message = event.data;
        if (!message || message.type !== RESULT || message.id !== id) return;
        clearTimeout(timer);
        channel.port1.close();
        if (message.ok) resolve(message.value);
        else reject(new Error(message.error));
      };
      // nosemgrep: javascript.browser.security.wildcard-postmessage-configuration.wildcard-postmessage-configuration - only RadShift pages may embed a widget (frame-ancestors, views.py)
      window.parent.postMessage({ type: REQUEST, id: id, op: op, key: key, value: value }, "*", [channel.port2]);
    });
  }

  window.radshift = window.radshift || {};
  window.radshift.storage = {
    get: function (key) { return call("get", key); },
    set: function (key, value) { return call("set", key, value); },
    remove: function (key) { return call("remove", key); },
    keys: function () { return call("keys"); },
  };
})();
