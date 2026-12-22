/**
 * Dev only. Some browser extensions (Bitdefender's, for one) stamp `bis_*`
 * attributes on elements before React hydrates, including on Next's own
 * wrappers where `suppressHydrationWarning` can't be set. This inline script
 * removes them as they appear, and stops shortly after load.
 */
export const STRIP_EXTENSION_ATTRS_SCRIPT = `(function () {
  var names = ["bis_skin_checked", "bis_register"];
  var selector = "[bis_skin_checked],[bis_register]";
  function clean(el) {
    names.forEach(function (name) { el.removeAttribute(name); });
  }
  function sweep() { document.querySelectorAll(selector).forEach(clean); }
  var observer = new MutationObserver(sweep);
  observer.observe(document.documentElement, {
    subtree: true, childList: true, attributes: true, attributeFilter: names
  });
  sweep();
  window.addEventListener("load", function () {
    setTimeout(function () { observer.disconnect(); }, 5000);
  });
})();`;
