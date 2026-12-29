import {T} from "./language.js";
import {$, button, el, label, icon, qs, request, size, toast} from "./common.js";

export function download(paper, compact) {
  const node = label(el("a", compact ? "square getPdf" : "getPdf"), T("下载 PDF · ") + paper.name);
  node.href = "/api/download?" + qs({p: paper.id, v: paper.v});
  node.download = paper.name + ".pdf";
  node.append(icon("download"));
  if (!compact) node.append(T("下载 PDF"));
  return node;
}

// A document selection pins each version. Project selections use server-side grants.
export function bundleParams(rows, mode) {
  const ids = rows.map(row => row.id).join(",");
  if (rows[0].papers) return {projects: ids, mode};
  return {ids, v: rows.map(row => row.v).join(","), mode};
}

function manifest(plan, title, mode, projects, visible) {
  const summary = el("div", "zipSummary");
  const list = el("div", "zipList");
  const byOwner = new Map();
  const standalone = [];
  let images = 0;
  for (const file of plan.files) {
    if (file.kind === "figure" || file.kind === "image") images++;
    if (file.kind === "image") {
      standalone.push(file);
    } else {
      if (!byOwner.has(file.owner)) byOwner.set(file.owner, []);
      byOwner.get(file.owner).push(file);
    }
  }
  summary.append(el("strong", "", title), el("span", "",
    plan.papers.length + T(" 篇 PDF · ") + images + T(" 张插图 · ") +
    plan.files.length + T(" 个文件 · ") + size(plan.size)));
  if (projects) summary.append(el("small", "", mode === "figures"
    ? T("包含可用 PDF、插图与题注，不含笔记、数据或源稿。") : T("包含项目内所有可用的文稿 PDF。")));
  const outside = plan.papers.filter(doc => visible && !visible.has(doc.id));
  if (outside.length) summary.append(el("small", "zipWarning", outside.length + T(" 篇不在当前结果中，已在下方标出。")));
  if (plan.partial) summary.append(el("small", "zipWarning", T("仅含已成功索引的文件，部分内容可能尚未同步。")));
  if (plan.skipped.length) summary.append(el("small", "zipWarning", T("缺少 PDF，已跳过 ") + plan.skipped.join("、")));

  function section(name, note, files, warning) {
    const box = el("section", "zipSection");
    const items = el("ul");
    box.append(el("strong", "", name));
    if (note) box.append(el("small", "", note));
    if (warning) box.append(el("small", "zipWarning", warning));
    for (const file of files) {
      const li = el("li");
      li.append(el("span", "", file.path), el("small", "", size(file.size)));
      items.append(li);
    }
    box.append(items);
    list.append(box);
  }
  for (const doc of plan.papers) {
    const warning = [
      outside.includes(doc) ? T("当前筛选外") : "",
      doc.status === "stale" ? T("待重新编译，将下载现有 PDF") : "",
      doc.missing ? doc.missing + T(" 张图缺失") : "",
    ].filter(Boolean).join(" · ");
    section(doc.name, doc.pdf, byOwner.get(doc.id) || [], warning);
  }
  if (standalone.length) section(T("项目独立插图"), "", standalone);
  list.tabIndex = 0;
  return {summary, list};
}

function saveArchive(blob, name) {
  const node = el("a");
  node.href = URL.createObjectURL(blob);
  node.download = name;
  document.body.append(node);
  node.click();
  node.remove();
  setTimeout(() => URL.revokeObjectURL(node.href), 60000);
}

/** Keep one request active and cancel either stage when the dialog closes. */
export function shelfDownloads({modal, selection, refresh}) {
  const sheet = $("sheet");
  let busy = false;

  async function run(task) {
    const controller = new AbortController();
    const cancel = () => controller.abort();
    sheet.addEventListener("close", cancel, {once: true});
    busy = true;
    selection();
    try {
      return await task(controller.signal);
    } finally {
      sheet.removeEventListener("close", cancel);
      busy = false;
      selection();
    }
  }

  async function open(rows, mode, visible) {
    if (busy || !rows.length) return;
    const projects = !!rows[0].papers;
    if (rows.length > 30 || (projects && rows.reduce((sum, row) => sum + row.pdfs, 0) > 30)) {
      toast(T("一次最多打包 30 个项目、30 份 PDF，请减少选择或逐篇下载"));
      return;
    }
    const params = bundleParams(rows, mode);
    const title = !projects ? T("已选文稿") : rows.length > 1
      ? T("已选的 ") + rows.length + T(" 个完整项目") : T("整个项目 · ") + rows[0].name;
    const inView = visible && new Set(visible.map(entry => entry.id));
    const loading = el("p", "fine", T("正在核对文件…"));
    modal(T("核对下载清单"), loading);
    let plan;
    try {
      plan = await run(async signal => {
        const response = await request("/api/bundle/plan?" + qs(params), {signal});
        return response.json();
      });
    } catch (err) {
      if (err.name !== "AbortError" && loading.isConnected && sheet.open) {
        loading.className = "accessError";
        loading.textContent = err.message;
      }
      return;
    }
    if (!loading.isConnected || !sheet.open) return;
    const {summary, list} = manifest(plan, title, mode, projects, inView);
    const error = el("p", "accessError");
    error.hidden = true;
    error.setAttribute("role", "alert");
    const back = button(T("取消"), () => sheet.close(), "plain");
    const confirm = button(T("确认下载 ZIP"), async () => {
      if (busy) return;
      confirm.disabled = true;
      confirm.lastElementChild.textContent = T("正在下载…");
      try {
        const blob = await run(async signal => {
          const url = "/api/bundle?" + qs({...params, expected: plan.digest});
          const response = await request(url, {signal});
          return response.blob();
        });
        if (!confirm.isConnected || !sheet.open) return;
        saveArchive(blob, plan.name);
        sheet.close();
        toast(T("已开始下载 ") + plan.name);
      } catch (err) {
        if (err.name !== "AbortError" && confirm.isConnected && sheet.open) {
          error.hidden = false;
          error.textContent = err.message || T("下载失败，请重新核对");
          confirm.hidden = true;
          back.textContent = T("返回重新选择");
          refresh();
        }
      }
    }, "primary", "download");
    confirm.id = "confirmDownload";
    const actions = el("div", "zipActions");
    actions.append(back, confirm);
    $("details").replaceChildren(summary, list, error, actions);
    list.focus({preventScroll: true});
  }
  return {open, get busy() { return busy; }};
}
