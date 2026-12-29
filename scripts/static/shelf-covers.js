import {T, pageCount} from "./language.js";
import {el, fileUrl, icon} from "./common.js";

const MAX_WORKERS = 2;
const CACHE_SIZE = 40;

/** One raster per document version, even if a hero and a card share a cover. */
export function shelfCovers({link, groupLink, progress}) {
  const cache = new Map();
  const targets = new Map();
  const waiting = new Set();
  const running = new Map();
  const keyOf = doc => doc.id + "-" + doc.v;

  const observer = new IntersectionObserver(entries => {
    for (const {target, isIntersecting} of entries) {
      const current = targets.get(target.dataset.key);
      if (isIntersecting && target.isConnected && current?.covers.has(target)) {
        waiting.add(target);
      } else {
        waiting.delete(target);
      }
    }
    draw();
  }, {rootMargin: "120px"});

  function track(doc) {
    const key = keyOf(doc);
    if (!targets.has(key)) targets.set(key, {doc, covers: new Set(), labels: new Set()});
    return targets.get(key);
  }

  function paint(node, doc, data) {
    const img = el("img");
    img.alt = "";
    img.src = data.src;
    node.replaceChildren(img);
    node.classList.add("loaded");
    node.dataset.pages = data.pages;
    waiting.delete(node);
    observer.unobserve(node);
    if (node.classList.contains("heroCover")) progress(doc, data.pages);
  }

  function cover(doc, cls, group) {
    const node = group ? groupLink(group, "cover " + cls) : link(doc, "cover " + cls);
    node.setAttribute("aria-label", T("打开 ") + (group || doc).name);
    node.tabIndex = -1;
    node.append(icon(group ? "folder" : "pdf"));
    if (!doc?.pdf) return node;
    const key = node.dataset.key = keyOf(doc);
    if (cache.has(key)) {
      paint(node, doc, cache.get(key));
    } else {
      track(doc).covers.add(node);
      observer.observe(node);
    }
    return node;
  }

  function pages(doc) {
    const node = el("span", "pageCount");
    const key = node.dataset.key = keyOf(doc);
    if (cache.has(key)) node.textContent = pageCount(cache.get(key).pages);
    else track(doc).labels.add(node);
    return node;
  }

  function draw() {
    for (const node of waiting) {
      if (running.size >= MAX_WORKERS) break;
      const key = node.dataset.key;
      const target = targets.get(key);
      if (!node.isConnected || !target) {
        waiting.delete(node);
        continue;
      }
      if (running.has(key)) continue;
      waiting.delete(node);
      const controller = new AbortController();
      running.set(key, controller);
      drawOne(target.doc, key, controller).finally(() => {
        running.delete(key);
        draw();
      });
    }
  }

  async function drawOne(doc, key, controller) {
    const expire = setTimeout(() => controller.abort(), 22000);
    let render, canvas;
    try {
      const {loadPDF, raster} = await import("./reader.js");
      const file = await loadPDF(fileUrl(doc.id, doc.pdf, doc.v), controller, () => {});
      const page = await file.doc.getPage(1);
      if (controller.signal.aborted) return;
      canvas = await raster(page, 480 / page.getViewport({scale: 1}).width, 380000, task => {
        render = task;
        controller.signal.addEventListener("abort", cancel, {once: true});
      });
      const target = targets.get(key);
      if (controller.signal.aborted || !target) return;
      const data = {src: canvas.toDataURL("image/jpeg", .83), pages: file.doc.numPages};
      cache.set(key, data);
      if (cache.size > CACHE_SIZE) cache.delete(cache.keys().next().value);
      for (const node of target.covers) paint(node, target.doc, data);
      for (const label of target.labels) label.textContent = pageCount(data.pages);
      targets.delete(key);
    } catch {
      // An incomplete PDF leaves its placeholder. Other workers can continue.
    } finally {
      clearTimeout(expire);
      controller.signal.removeEventListener("abort", cancel);
      controller.abort();
      if (canvas) canvas.width = canvas.height = 0;
    }
    function cancel() { render?.cancel(); }
  }

  function reset() {
    observer.disconnect();
    waiting.clear();
    targets.clear();
    // A synchronous re-render may reuse a job for the same document version.
    if (running.size) queueMicrotask(() => {
      for (const [key, controller] of running) {
        if (!targets.get(key)?.covers.size) controller.abort();
      }
    });
  }

  return {cover, pages, reset};
}
