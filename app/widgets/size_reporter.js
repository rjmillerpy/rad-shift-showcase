/* Tells the page around a widget how tall its content is, so the frame can
 * grow to fit (a Freedoom controls panel opening, say) instead of clipping.
 *
 * Posts {type: "radshift:size", height} to the parent whenever the height
 * changes. The parent decides what to do with it, within its own limits
 * (src/components/ResizableFrame.tsx in the frontend). Measured from
 * the bottoms of <body>'s children, not scrollHeight: a body set to 100% of
 * the frame would otherwise report the frame's own height and never shrink.
 */
(function () {
  "use strict";
  var SIZE = "radshift:size";
  var last = -1;
  var pending = false;

  function contentHeight() {
    var body = document.body;
    if (!body) return 0;
    var bottom = 0;
    for (var i = 0; i < body.children.length; i++) {
      var child = body.children[i];
      if (child.tagName === "SCRIPT" || child.tagName === "STYLE") continue;
      var rect = child.getBoundingClientRect();
      var margin = parseFloat(getComputedStyle(child).marginBottom) || 0;
      bottom = Math.max(bottom, rect.bottom + margin + window.scrollY);
    }
    var pad = parseFloat(getComputedStyle(body).paddingBottom) || 0;
    return Math.ceil(bottom > 0 ? bottom + pad : document.documentElement.scrollHeight);
  }

  function report() {
    pending = false;
    var height = contentHeight();
    if (height === last || height <= 0) return;
    last = height;
    // A sandboxed frame has no origin to name its parent by, and a height is
    // nothing secret; only RadShift pages may embed it (frame-ancestors).
    // nosemgrep: javascript.browser.security.wildcard-postmessage-configuration.wildcard-postmessage-configuration - a height only; frame-ancestors limits who embeds it
    window.parent.postMessage({ type: SIZE, height: height }, "*");
  }

  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(report);
  }

  function watch() {
    if (!document.body) return;
    if (typeof ResizeObserver === "function") {
      var sizes = new ResizeObserver(schedule);
      var observeChildren = function () {
        for (var i = 0; i < document.body.children.length; i++) sizes.observe(document.body.children[i]);
      };
      sizes.observe(document.body);
      observeChildren();
      new MutationObserver(function () { observeChildren(); schedule(); })
        .observe(document.body, { childList: true });
    }
    document.addEventListener("toggle", schedule, true);
    window.addEventListener("load", schedule);
    schedule();
  }

  if (document.body) watch();
  else document.addEventListener("DOMContentLoaded", watch);
})();
