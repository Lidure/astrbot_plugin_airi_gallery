import { uploadFastBatches } from "./fast_upload_batches.mjs";
import { MoveSelection } from "./move_selection.mjs";

let bridge;
try { bridge = window.AstrBotPluginPage; } catch (error) { bridge = null; }
try { if (bridge) await bridge.ready(); } catch (error) { bridge = null; }

const API_BASE = "/api";
const $ = id => document.getElementById(id);

async function apiGet(endpoint, params) {
  if (bridge?.apiGet) return await bridge.apiGet(endpoint, params);
  let url = `${API_BASE}/${endpoint}`;
  if (params) {
    const query = new URLSearchParams(Object.entries(params).map(([key, value]) => [key, String(value)]));
    url += `?${query}`;
  }
  const response = await fetch(url);
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload?.error || `请求失败 (${response.status})`);
  return payload;
}

async function apiPost(endpoint, data) {
  if (bridge?.apiPost) return await bridge.apiPost(endpoint, data);
  const response = await fetch(`${API_BASE}/${endpoint}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload?.error || `请求失败 (${response.status})`);
  return payload;
}

const ALL_CATEGORY = "\u0000ALL";
let categories = [];
let currentCat = "";
let sortMode = "time_desc";
let gridRequestId = 0;
let currentPage = 1;
let totalPages = 1;
let perPage = 21;
let pendingFiles = [];
let fastUploadRunning = false;
let moveMode = false;
let moveDialogState = null;
let movePreviewGallery = null;
let moveThumbReturnFocus = null;
let moveBusy = false;
let categoryDeletePlan = null;
let categoryDeleteBusy = false;
const moveSelection = new MoveSelection(50);
let activeView = "gallery";
let syncConflictsLoaded = false;
let syncConflictsBusy = false;
let syncConflictResolving = false;
let syncConflictLoadId = 0;
let syncConflictSnapshot = [];
let syncConflictSnapshotUpdatedAt = "";
let syncConflictHistoryLoaded = false;
const syncConflictPreviewUrls = new Set();
let aliases = [];
let aliasesLoaded = false;
let aliasesDirty = false;
const imgCache = {};
let gridImageObserver = null;
let modalObjectUrl = "";
const uploadPreviewObjectUrls = new Set();

const galleryViewTab = $("view-gallery-tab");
const aliasesViewTab = $("view-aliases-tab");
const syncConflictsViewTab = $("view-conflicts-tab");
const galleryView = $("view-gallery");
const aliasesView = $("view-aliases");
const syncConflictsView = $("view-conflicts");
const syncConflictReload = $("sync-conflict-reload");
const syncConflictSummary = $("sync-conflict-summary");
const syncConflictList = $("sync-conflict-list");
const syncConflictHistorySummary = $("sync-conflict-history-summary");
const syncConflictHistoryList = $("sync-conflict-history-list");
const syncConflictConfirmMask = $("sync-conflict-confirm-mask");
const syncConflictConfirmSummary = $("sync-conflict-confirm-summary");
const syncConflictConfirmLabel = $("sync-conflict-confirm-label");
const syncConflictConfirmInput = $("sync-conflict-confirm-input");
const syncConflictConfirmCancel = $("sync-conflict-confirm-cancel");
const syncConflictConfirmSubmit = $("sync-conflict-confirm-submit");
let syncConflictConfirmation = null;
let syncConflictPhrase = "";
const tabs = $("tabs");
const grid = $("grid");
const upSel = $("up-sel");
const upInput = $("up-input");
const dropZone = $("drop");
const fileInput = $("file");
const preview = $("preview");
const upActions = $("up-actions");
const upBtn = $("up-btn");
const fastUpBtn = $("up-fast-btn");
const fastUploadProgress = $("fast-upload-progress");
const fastUploadProgressText = $("fast-upload-progress-text");
const fastUploadProgressBar = $("fast-upload-progress-bar");
const upCount = $("up-count");
const mask = $("mask");
const modalImage = $("mimg");
const closeBtn = $("close");
const compareMask = $("compare-mask");
const compareTitle = $("compare-title");
const compareList = $("compare-list");
const compareYes = $("compare-yes");
const compareNo = $("compare-no");
const pager = $("pager");
const prevBtn = $("prev-btn");
const nextBtn = $("next-btn");
const firstBtn = $("first-btn");
const lastBtn = $("last-btn");
const pageSel = $("page-sel");
const perPageInput = $("per-page-input");
const browseSort = $("browse-sort");
const aliasInput = $("alias-input");
const aliasCategorySelect = $("alias-category-select");
const aliasCategoryInput = $("alias-category-input");
const aliasAddBtn = $("alias-add-btn");
const aliasTableBody = $("alias-tbody");
const aliasSaveBtn = $("alias-save-btn");
const aliasReloadBtn = $("alias-reload-btn");
const aliasSummary = $("alias-summary");
const aliasDirtyState = $("alias-dirty-state");
const moveModeBtn = $("move-mode-btn");
const deleteCategoryBtn = $("delete-category-btn");
const deleteCategoryMask = $("delete-category-mask");
const deleteCategorySummary = $("delete-category-summary");
const deleteCategoryName = $("delete-category-name");
const deleteCategoryCancel = $("delete-category-cancel");
const deleteCategoryConfirm = $("delete-category-confirm");
const moveToolbar = $("move-toolbar");
const moveCount = $("move-selected-count");
const moveSelectPage = $("move-select-page");
const moveClear = $("move-clear");
const moveOpen = $("move-open");
const moveMask = $("move-mask");
const moveDescription = $("move-description");
const movePreviewGrid = $("move-preview-grid");
const moveTargetSelect = $("move-target-select");
const moveTargetNew = $("move-target-new");
const moveReview = $("move-review");
const moveCancel = $("move-cancel");
const moveContinue = $("move-continue");

function showMsg(text, ok = true) {
  document.querySelector(".toast")?.remove();
  const message = document.createElement("div");
  message.className = `toast ${ok ? "toast-ok" : "toast-err"}`;
  message.setAttribute("role", ok ? "status" : "alert");
  message.textContent = text;
  document.body.appendChild(message);
  window.setTimeout(() => message.remove(), 3500);
}

function switchView(viewName) {
  if (!["gallery", "aliases", "conflicts"].includes(viewName)) return;
  activeView = viewName;
  const showGallery = viewName === "gallery";
  const showAliases = viewName === "aliases";
  const showConflicts = viewName === "conflicts";
  galleryView.hidden = !showGallery;
  aliasesView.hidden = !showAliases;
  syncConflictsView.hidden = !showConflicts;
  galleryViewTab.classList.toggle("active", showGallery);
  aliasesViewTab.classList.toggle("active", showAliases);
  syncConflictsViewTab.classList.toggle("active", showConflicts);
  galleryViewTab.setAttribute("aria-selected", String(showGallery));
  aliasesViewTab.setAttribute("aria-selected", String(showAliases));
  syncConflictsViewTab.setAttribute("aria-selected", String(showConflicts));
  if (showAliases && !aliasesLoaded) void loadAliases(false);
  if (showConflicts) {
    if (!syncConflictsLoaded) void loadSyncConflicts(false);
    if (!syncConflictHistoryLoaded) void loadSyncConflictHistory(false);
  }
}

galleryViewTab.addEventListener("click", () => switchView("gallery"));
aliasesViewTab.addEventListener("click", () => switchView("aliases"));
syncConflictsViewTab.addEventListener("click", () => switchView("conflicts"));
for (const tab of [galleryViewTab, aliasesViewTab, syncConflictsViewTab]) {
  tab.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight"].includes(event.key)) return;
    event.preventDefault();
    const viewTabs = [galleryViewTab, aliasesViewTab, syncConflictsViewTab];
    const currentIndex = viewTabs.indexOf(tab);
    const nextIndex = (currentIndex + (event.key === "ArrowRight" ? 1 : viewTabs.length - 1)) % viewTabs.length;
    viewTabs[nextIndex].focus();
    viewTabs[nextIndex].click();
  });
}

function formatConflictBytes(value) {
  const size = Number(value);
  if (!Number.isFinite(size) || size < 0) return "未知";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(2)} MB`;
}

function appendConflictMeta(container, label, value, key = "") {
  const row = document.createElement("div");
  row.className = "sync-conflict-meta-row";
  const name = document.createElement("span");
  name.className = "sync-conflict-meta-label";
  name.textContent = label;
  const content = document.createElement("code");
  content.className = "sync-conflict-meta-value";
  if (key) content.dataset.meta = key;
  content.textContent = value || "—";
  row.append(name, content);
  container.append(row);
}

function releaseConflictCardPreviews(card) {
  for (const image of card.querySelectorAll("img[data-conflict-object-url]")) {
    const url = image.dataset.conflictObjectUrl || "";
    if (url) {
      try { URL.revokeObjectURL(url); } catch (error) { /* ignore stale preview URLs */ }
      syncConflictPreviewUrls.delete(url);
    }
    delete image.dataset.conflictObjectUrl;
    image.removeAttribute("src");
  }
}

const SYNC_CONFLICT_CACHE_DB = "airi-gallery-webui-cache";
const SYNC_CONFLICT_CACHE_STORE = "snapshots";

function openSyncConflictCacheDb() {
  if (!("indexedDB" in window)) return Promise.reject(new Error("浏览器不支持本地缓存"));
  // Each operation owns its connection; never reuse a promise to a closed database.
  return new Promise((resolve, reject) => {
    const request = window.indexedDB.open(SYNC_CONFLICT_CACHE_DB, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      if (!db.objectStoreNames.contains(SYNC_CONFLICT_CACHE_STORE)) {
        db.createObjectStore(SYNC_CONFLICT_CACHE_STORE);
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error || new Error("打开本地缓存失败"));
    request.onblocked = () => reject(new Error("本地缓存被其他页面占用"));
  });
}

async function readSyncConflictCache() {
  let db;
  try {
    db = await openSyncConflictCacheDb();
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(SYNC_CONFLICT_CACHE_STORE, "readonly");
      const request = tx.objectStore(SYNC_CONFLICT_CACHE_STORE).get("latest");
      request.onsuccess = () => resolve(request.result || null);
      request.onerror = () => reject(request.error || new Error("读取冲突缓存失败"));
      tx.onerror = () => reject(tx.error || new Error("读取冲突缓存失败"));
    });
  } catch (error) {
    return null;
  } finally {
    db?.close();
  }
}

async function writeSyncConflictCache() {
  let db;
  try {
    db = await openSyncConflictCacheDb();
    const conflicts = syncConflictSnapshot.map(conflict => {
      const cached = JSON.parse(JSON.stringify(conflict));
      // A ticket is short-lived, single-use and must never survive in browser storage.
      delete cached.ticket;
      cached.cached_snapshot = true;
      return cached;
    });
    const snapshot = {
      version: 1,
      updatedAt: syncConflictSnapshotUpdatedAt || new Date().toISOString(),
      conflicts,
    };
    await new Promise((resolve, reject) => {
      const tx = db.transaction(SYNC_CONFLICT_CACHE_STORE, "readwrite");
      tx.objectStore(SYNC_CONFLICT_CACHE_STORE).put(snapshot, "latest");
      tx.oncomplete = resolve;
      tx.onerror = () => reject(tx.error || new Error("保存冲突缓存失败"));
      tx.onabort = () => reject(tx.error || new Error("保存冲突缓存失败"));
    });
    return true;
  } catch (error) {
    return false;
  } finally {
    db?.close();
  }
}

function conflictSnapshotKey(conflict) {
  return [
    conflict?.path || "",
    conflict?.local?.blob_sha || "",
    conflict?.remote?.blob_sha || "",
  ].join("|");
}

function formatConflictDate(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "时间未知" : date.toLocaleString();
}

function createSyncConflictCard(conflict) {
  const card = document.createElement("article");
  card.className = "sync-conflict-card";
  if (conflict.history_status === "skipped") card.classList.add("is-skipped");
  card.dataset.ticket = conflict.ticket || "";

  const heading = document.createElement("div");
  heading.className = "sync-conflict-card-heading";
  const title = document.createElement("h3");
  title.textContent = conflict.path || "未知文件";
  const badge = document.createElement("span");
  badge.className = "sync-conflict-badge";
  badge.textContent = conflict.history_status === "skipped"
    ? "此前已跳过 · 可重新处理"
    : (conflict.can_resolve ? "内容不同" : "无法安全读取");
  heading.append(title, badge);
  card.append(heading);

  const compare = document.createElement("div");
  compare.className = "sync-conflict-compare";
  const sides = [
    { key: "local", title: "树莓派本地", size: conflict.local?.size, sha: conflict.local?.sha256, timeLabel: "服务器文件时间", time: conflict.local?.mtime_text },
    { key: "remote", title: "GitHub 远端", size: conflict.remote?.size, sha: "", timeLabel: "最近提交时间", time: conflict.remote?.commit_time },
  ];

  for (const side of sides) {
    const panel = document.createElement("section");
    panel.className = "sync-conflict-side sync-conflict-side-" + side.key;
    const panelTitle = document.createElement("h4");
    panelTitle.textContent = side.title;
    const imageButton = document.createElement("button");
    imageButton.type = "button";
    imageButton.className = "sync-conflict-preview-button";
    imageButton.setAttribute("aria-label", "放大查看" + side.title + "图片");
    const image = document.createElement("img");
    image.alt = side.title + "：" + (conflict.name || "");
    image.loading = "lazy";
    image.hidden = true;
    image.onerror = () => {
      const hint = panel.querySelector(".sync-conflict-preview-hint");
      if (hint) hint.textContent = "浏览器无法解码该预览图片，请刷新后重试。";
      panel.classList.add("preview-unavailable");
    };
    imageButton.append(image);
    imageButton.addEventListener("click", () => {
      const data = image.dataset.previewPayload;
      if (!data) return;
      try {
        const payload = JSON.parse(data);
        if (!setModalImagePayload(payload, side.title + " · " + conflict.path)) {
          showMsg("图片预览数据无效", false);
        }
      } catch (error) {
        showMsg("图片预览数据无效", false);
      }
    });
    const hint = document.createElement("p");
    hint.className = "sync-conflict-preview-hint";
    hint.textContent = conflict.cached_snapshot
      ? "上次保存的预览"
      : (conflict.ticket ? "正在加载预览…" : "当前没有可用预览");
    const meta = document.createElement("div");
    meta.className = "sync-conflict-meta";
    appendConflictMeta(meta, "文件大小", formatConflictBytes(side.size), side.key + "-size");
    appendConflictMeta(meta, "SHA-256", side.sha || "预览后显示", side.key + "-sha256");
    appendConflictMeta(
      meta,
      "Git Blob SHA",
      side.key === "local" ? (conflict.local?.blob_sha || "—") : (conflict.remote?.blob_sha || "—"),
      side.key + "-blob-sha",
    );
    appendConflictMeta(meta, side.timeLabel, side.time || "—", side.key + "-time");
    panel.append(panelTitle, imageButton, hint, meta);
    compare.append(panel);
  }
  card.append(compare);

  if (conflict.error) {
    const warning = document.createElement("p");
    warning.className = "sync-conflict-error";
    warning.textContent = conflict.error;
    card.append(warning);
  }

  const actions = document.createElement("div");
  actions.className = "sync-conflict-actions";
  if (conflict.cached_snapshot) {
    const cachedHint = document.createElement("p");
    cachedHint.className = "sync-conflict-cache-hint";
    cachedHint.textContent = "这是上次保存的只读快照。重新检查并重新核对后，才能执行覆盖或跳过操作。";
    actions.append(cachedHint);
  } else if (conflict.can_resolve && conflict.ticket) {
    const keepLocal = document.createElement("button");
    keepLocal.type = "button";
    keepLocal.className = "btn btn-primary";
    keepLocal.textContent = "保留本地 → 覆盖 GitHub";
    keepLocal.addEventListener("click", () => void resolveSyncConflict(conflict, card, "keep_local"));

    const keepRemote = document.createElement("button");
    keepRemote.type = "button";
    keepRemote.className = "btn btn-save";
    keepRemote.textContent = "保留 GitHub → 覆盖本地";
    keepRemote.addEventListener("click", () => void resolveSyncConflict(conflict, card, "keep_remote"));

    const skip = document.createElement("button");
    skip.type = "button";
    skip.className = "btn btn-quiet";
    skip.textContent = "暂时跳过";
    skip.addEventListener("click", () => void resolveSyncConflict(conflict, card, "skip"));
    actions.append(keepLocal, keepRemote, skip);
  } else {
    const unavailable = document.createElement("p");
    unavailable.className = "sync-conflict-error";
    unavailable.textContent = "该文件当前无法安全读取，暂不提供覆盖操作。";
    actions.append(unavailable);
  }
  card.append(actions);
  const status = document.createElement("p");
  status.className = "sync-conflict-operation-status";
  status.setAttribute("role", "status");
  status.hidden = true;
  card.append(status);
  return card;
}

function applySyncConflictPreview(conflict, card, preview) {
  if (!preview || !card.isConnected) return;
  for (const side of ["local", "remote"]) {
    const panel = card.querySelector(".sync-conflict-side-" + side);
    const image = panel?.querySelector("img");
    const hint = panel?.querySelector(".sync-conflict-preview-hint");
    const data = preview[side] || {};
    if (!panel || !image) continue;

    const size = panel.querySelector('[data-meta="' + side + '-size"]');
    const sha = panel.querySelector('[data-meta="' + side + '-sha256"]');
    const blobSha = panel.querySelector('[data-meta="' + side + '-blob-sha"]');
    const time = panel.querySelector('[data-meta="' + side + '-time"]');
    if (size && Number.isFinite(Number(data.size))) size.textContent = formatConflictBytes(data.size);
    if (sha && data.sha256) sha.textContent = data.sha256;
    if (blobSha && data.blob_sha) blobSha.textContent = data.blob_sha;
    if (time && (data.commit_time || data.mtime_text)) time.textContent = data.commit_time || data.mtime_text;

    if (!data.image) {
      if (hint) hint.textContent = data.preview_error || "该侧暂时无法生成预览；另一侧仍可单独查看。";
      panel.classList.add("preview-unavailable");
      continue;
    }

    const payload = { image: data.image, contentType: data.content_type || "image/jpeg" };
    image.dataset.previewPayload = JSON.stringify(payload);
    const url = makeBlobUrl(data.image, data.content_type || "image/jpeg");
    if (!url) {
      if (hint) hint.textContent = "预览数据解码失败，请刷新后重试。";
      panel.classList.add("preview-unavailable");
      continue;
    }
    image.dataset.conflictObjectUrl = url;
    image.hidden = false;
    image.src = url;
    syncConflictPreviewUrls.add(url);
    if (hint) hint.textContent = "点击图片可放大查看";
    panel.classList.remove("preview-unavailable");
  }
}

async function loadSyncConflictPreview(conflict, card) {
  if (!conflict.ticket || !card.isConnected) return;
  try {
    const result = await apiGet("sync_conflict_preview", { ticket: conflict.ticket });
    if (!result?.ok) throw new Error(result?.error || "预览加载失败");
    if (!card.isConnected || card.dataset.ticket !== conflict.ticket) return;
    conflict.preview = result;
    applySyncConflictPreview(conflict, card, result);
    void writeSyncConflictCache();
  } catch (error) {
    if (!card.isConnected) return;
    conflict.preview = {
      local: { preview_error: error.message || "本地预览加载失败" },
      remote: { preview_error: error.message || "远端预览加载失败" },
    };
    applySyncConflictPreview(conflict, card, conflict.preview);
    card.classList.add("preview-failed");
    void writeSyncConflictCache();
  }
}

async function loadSyncConflictHistory(force = false) {
  if (syncConflictHistoryLoaded && !force) return;
  syncConflictHistorySummary.textContent = "正在读取处理历史…";
  try {
    const result = await apiGet("sync_conflict_history");
    if (!result?.ok) throw new Error(result?.error || "读取处理历史失败");
    syncConflictHistoryLoaded = true;
    const entries = Array.isArray(result.history) ? result.history : [];
    syncConflictHistoryList.replaceChildren();
    if (!entries.length) {
      syncConflictHistorySummary.textContent = "还没有处理记录。跳过或成功解决的冲突会保留在这里。";
      return;
    }
    syncConflictHistorySummary.textContent = "共保存 " + entries.length + " 条记录，最多显示最近 100 条。";
    for (const entry of entries) {
      const row = document.createElement("article");
      row.className = "sync-conflict-history-row";
      const main = document.createElement("div");
      main.className = "sync-conflict-history-main";
      const path = document.createElement("strong");
      path.textContent = entry.path || "未知文件";
      const detail = document.createElement("span");
      const actionLabel = entry.action === "skip"
        ? "暂时跳过"
        : (entry.action === "keep_local" ? "保留本地并覆盖 GitHub" : "保留 GitHub 并覆盖本地");
      detail.textContent = actionLabel + " · " + formatConflictDate(entry.created_at);
      main.append(path, detail);
      const state = document.createElement("span");
      state.className = "sync-conflict-history-status " + (entry.status === "skipped" ? "is-skipped" : "is-resolved");
      state.textContent = entry.status === "skipped" ? "已跳过" : "已解决";
      row.append(main, state);
      syncConflictHistoryList.append(row);
    }
  } catch (error) {
    syncConflictHistoryLoaded = false;
    syncConflictHistorySummary.textContent = error.message || "处理历史读取失败";
  }
}

function finishSyncConflictConfirmation(value) {
  const pending = syncConflictConfirmation;
  if (!pending) return;
  syncConflictConfirmation = null;
  syncConflictConfirmMask.hidden = true;
  syncConflictConfirmInput.value = "";
  pending(value);
}

syncConflictConfirmInput.addEventListener("input", () => {
  syncConflictConfirmSubmit.disabled = syncConflictConfirmInput.value !== syncConflictPhrase;
});
syncConflictConfirmCancel.addEventListener("click", () => finishSyncConflictConfirmation(null));
syncConflictConfirmSubmit.addEventListener("click", () => {
  if (!syncConflictConfirmSubmit.disabled) finishSyncConflictConfirmation(syncConflictPhrase);
});
syncConflictConfirmMask.addEventListener("click", event => {
  if (event.target === syncConflictConfirmMask) finishSyncConflictConfirmation(null);
});
document.addEventListener("keydown", event => {
  if (syncConflictConfirmMask.hidden) return;
  if (event.key === "Escape") finishSyncConflictConfirmation(null);
  if (event.key === "Enter" && !syncConflictConfirmSubmit.disabled) {
    event.preventDefault();
    finishSyncConflictConfirmation(syncConflictPhrase);
  }
});

function confirmSyncConflict(conflict, action) {
  const keepLocal = action === "keep_local";
  syncConflictPhrase = keepLocal ? "覆盖远端" : "覆盖本地";
  syncConflictConfirmSummary.textContent = (keepLocal
    ? "保留树莓派本地版本，覆盖 GitHub 远端文件："
    : "保留 GitHub 版本，覆盖树莓派本地文件：") + conflict.path;
  syncConflictConfirmLabel.textContent = "请输入“" + syncConflictPhrase + "”确认";
  syncConflictConfirmInput.value = "";
  syncConflictConfirmSubmit.disabled = true;
  syncConflictConfirmMask.hidden = false;
  syncConflictConfirmInput.focus();
  return new Promise(resolve => { syncConflictConfirmation = resolve; });
}

async function resolveSyncConflict(conflict, card, action) {
  if (!conflict.ticket || card.dataset.busy === "true") return;
  if (syncConflictResolving || syncConflictsBusy) {
    showMsg("另一个冲突操作正在进行，请稍后重试。", false);
    return;
  }
  syncConflictResolving = true;
  card.dataset.busy = "true";
  syncConflictReload.disabled = true;
  const buttons = [...card.querySelectorAll(".sync-conflict-actions button")];
  for (const button of buttons) button.disabled = true;
  const status = card.querySelector(".sync-conflict-operation-status");
  try {
    let confirmation = "";
    if (action === "keep_local" || action === "keep_remote") {
      confirmation = await confirmSyncConflict(conflict, action);
      if (confirmation === null) return;
    }
    status.hidden = false;
    status.classList.remove("is-error");
    status.textContent = action === "skip"
      ? "正在保存跳过记录…"
      : "正在校验远端文件、备份双方版本并处理冲突，请勿重复点击…";
    const result = await apiPost("sync_conflicts", {
      action,
      ticket: conflict.ticket,
      confirmation,
    });
    if (!result?.ok) throw new Error(result?.error || "冲突处理失败");
    releaseConflictCardPreviews(card);
    if (action === "skip") {
      conflict.ticket = "";
      conflict.history_status = "skipped";
      conflict.history_at = new Date().toISOString();
      conflict.cached_snapshot = true;
      card.dataset.ticket = "";
      card.classList.add("is-skipped");
      const badge = card.querySelector(".sync-conflict-badge");
      if (badge) badge.textContent = "已跳过";
      const actions = card.querySelector(".sync-conflict-actions");
      if (actions) actions.textContent = "双方文件均未修改。该记录已保存；如需重新处理，请点击上方重新检查。";
      status.textContent = "已跳过，双方文件均未修改。";
      void writeSyncConflictCache();
      void loadSyncConflictHistory(true);
      showMsg("已跳过该冲突，双方文件均未修改。");
    } else {
      syncConflictSnapshot = syncConflictSnapshot.filter(item => conflictSnapshotKey(item) !== conflictSnapshotKey(conflict));
      card.remove();
      void writeSyncConflictCache();
      const remaining = syncConflictList.querySelectorAll(".sync-conflict-card").length;
      syncConflictSummary.textContent = remaining
        ? "尚有 " + remaining + " 项冲突待处理。"
        : "当前清单中的冲突已全部处理完成。";
      void loadSyncConflictHistory(true);
      showMsg(
        (action === "keep_local" ? "已保留本地版本并更新 GitHub" : "已保留 GitHub 版本并更新本地") + "。" +
        (result.warning ? " " + result.warning : "")
      );
    }
  } catch (error) {
    const message = error.message || "冲突处理失败，请重新检查后重试";
    status.hidden = false;
    status.classList.add("is-error");
    status.textContent = message;
    showMsg(message, false);
    if (/已变化|已过期|已失效|SHA/.test(message)) {
      syncConflictsLoaded = false;
      status.textContent += " 请点击上方重新检查。";
    }
  } finally {
    syncConflictResolving = false;
    card.dataset.busy = "false";
    syncConflictReload.disabled = syncConflictsBusy;
    for (const button of buttons) button.disabled = !conflict.ticket;
  }
}

function renderSyncConflictSnapshot(conflicts, cached = false) {
  releasePreviewObjectUrls(syncConflictPreviewUrls);
  syncConflictList.replaceChildren();
  if (!conflicts.length) {
    const empty = document.createElement("div");
    empty.className = "empty sync-conflict-empty";
    empty.textContent = "当前保存的清单中没有待处理的同步冲突。";
    syncConflictList.append(empty);
    return;
  }
  for (const conflict of conflicts) {
    const displayConflict = cached
      ? { ...conflict, ticket: "", cached_snapshot: true }
      : conflict;
    const card = createSyncConflictCard(displayConflict);
    syncConflictList.append(card);
    if (cached) {
      if (conflict.preview) applySyncConflictPreview(displayConflict, card, conflict.preview);
      else {
        for (const hint of card.querySelectorAll(".sync-conflict-preview-hint")) {
          hint.textContent = "尚未保存预览；重新检查后可重新加载。";
        }
      }
    } else if (conflict.preview) {
      applySyncConflictPreview(conflict, card, conflict.preview);
    } else if (conflict.ticket) {
      void loadSyncConflictPreview(conflict, card);
    }
  }
}

async function loadSyncConflicts(force = false) {
  if (syncConflictResolving || syncConflictsBusy || (syncConflictsLoaded && !force)) return;
  syncConflictsBusy = true;
  const requestId = ++syncConflictLoadId;
  syncConflictReload.disabled = true;
  syncConflictSummary.textContent = force
    ? "正在重新检查 GitHub 文件树与本地图库…"
    : "正在恢复上次保存的冲突清单…";
  try {
    if (!force) {
      const cached = await readSyncConflictCache();
      if (requestId !== syncConflictLoadId) return;
      if (cached?.version === 1 && Array.isArray(cached.conflicts)) {
        syncConflictSnapshot = cached.conflicts;
        syncConflictSnapshotUpdatedAt = cached.updatedAt || "";
        syncConflictsLoaded = true;
        renderSyncConflictSnapshot(syncConflictSnapshot, true);
        syncConflictSummary.textContent =
          "显示上次检查于 " + formatConflictDate(syncConflictSnapshotUpdatedAt) +
          " 的本地缓存快照（只读，未访问 GitHub）。点击“重新检查”获取最新状态和新的操作凭证。";
        return;
      }
    }

    const previousByKey = new Map(syncConflictSnapshot.map(item => [conflictSnapshotKey(item), item]));
    const result = await apiGet("sync_conflicts");
    if (!result?.ok) throw new Error(result?.error || "读取同步冲突失败");
    if (requestId !== syncConflictLoadId) return;
    const conflicts = Array.isArray(result.conflicts) ? result.conflicts : [];
    for (const conflict of conflicts) {
      const previous = previousByKey.get(conflictSnapshotKey(conflict));
      if (previous?.preview?.remote?.image) conflict.preview = previous.preview;
    }
    syncConflictSnapshot = conflicts;
    syncConflictSnapshotUpdatedAt = new Date().toISOString();
    syncConflictsLoaded = true;
    void writeSyncConflictCache();
    syncConflictSummary.textContent = conflicts.length
      ? "发现 " + (result.count ?? conflicts.length) + " 项同路径内容冲突。预览可分别加载；无法识别的一侧不会影响另一侧。"
      : "未发现同路径内容冲突，本地与 GitHub 的同名图片内容一致。";
    if (result.truncated) {
      syncConflictSummary.textContent += " 当前最多显示 100 项，请处理后刷新查看剩余项目。";
    }
    renderSyncConflictSnapshot(conflicts, false);
    void loadSyncConflictHistory(true);
  } catch (error) {
    if (requestId !== syncConflictLoadId) return;
    syncConflictsLoaded = false;
    syncConflictSummary.textContent = syncConflictSnapshot.length
      ? "重新检查失败：" + (error.message || "未知错误") + "。仍保留上次清单，可稍后重试。"
      : (error.message || "同步冲突清单读取失败");
    if (!syncConflictSnapshot.length) {
      const retry = document.createElement("button");
      retry.type = "button";
      retry.className = "btn btn-quiet";
      retry.textContent = "重新尝试";
      retry.addEventListener("click", () => void loadSyncConflicts(true));
      syncConflictList.replaceChildren(retry);
    } else {
      syncConflictSummary.textContent += "（上次清单时间：" + formatConflictDate(syncConflictSnapshotUpdatedAt) + "）";
    }
  } finally {
    if (requestId === syncConflictLoadId) {
      syncConflictsBusy = false;
      syncConflictReload.disabled = false;
    }
  }
}

syncConflictReload.addEventListener("click", () => {
  syncConflictsLoaded = false;
  void loadSyncConflicts(true);
  void loadSyncConflictHistory(true);
});

function makeBlobUrl(data, contentType) {
  if (!data) return "";
  try {
    const binary = atob(data);
    const bytes = new Uint8Array(binary.length);
    for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index);
    return URL.createObjectURL(new Blob([bytes], { type: contentType || "image/png" }));
  } catch (error) {
    return "";
  }
}

function normalizeImagePayload(payload) {
  if (typeof payload === "string") {
    return { image: payload, contentType: "image/png" };
  }
  return {
    image: payload?.image || payload?.data || "",
    contentType: payload?.content_type || payload?.ct || "image/png",
  };
}

function releasePreviewObjectUrls(urls) {
  for (const url of urls) {
    try { URL.revokeObjectURL(url); } catch (error) { /* ignore stale URLs */ }
  }
  urls.clear();
}

function releaseModalObjectUrl() {
  if (!modalObjectUrl) return;
  try { URL.revokeObjectURL(modalObjectUrl); } catch (error) { /* ignore stale URLs */ }
  modalObjectUrl = "";
}

function setModalImagePayload(data, alt) {
  const payload = normalizeImagePayload(data);
  const url = makeBlobUrl(payload.image, payload.contentType);
  if (!url) return false;
  releaseModalObjectUrl();
  modalObjectUrl = url;
  modalImage.src = url;
  modalImage.alt = alt;
  mask.classList.add("show");
  closeBtn.focus();
  return true;
}

function revokeGridImageUrl(image) {
  const url = image?.dataset?.objectUrl || "";
  if (!url) return;
  try { URL.revokeObjectURL(url); } catch (error) { /* ignore stale URLs */ }
  delete image.dataset.objectUrl;
}

function releaseGridImageResources() {
  if (gridImageObserver) {
    gridImageObserver.disconnect();
    gridImageObserver = null;
  }
  for (const image of grid.querySelectorAll("img[data-object-url]")) {
    revokeGridImageUrl(image);
    image.removeAttribute("src");
  }
}

async function loadGridImage(image) {
  if (!image?.isConnected) return;
  if (image.dataset.loadState === "loading" || image.dataset.loadState === "loaded") return;
  const category = image.dataset.category || "";
  const name = image.dataset.name || "";
  if (!category || !name) return;
  image.dataset.loadState = "loading";
  try {
    const data = await apiGet("category_image", { category, name });
    const payload = normalizeImagePayload(data);
  const url = makeBlobUrl(payload.image, payload.contentType);
    if (!url) throw new Error("图片数据为空");
    if (!image.isConnected || image.dataset.category !== category || image.dataset.name !== name) {
      URL.revokeObjectURL(url);
      return;
    }
    revokeGridImageUrl(image);
    image.dataset.objectUrl = url;
    image.src = url;
    image.dataset.loadState = "loaded";
  } catch (error) {
    if (image.isConnected) image.dataset.loadState = "failed";
    console.warn("[gallery] failed to lazy-load image", category, name, error);
  }
}

function observeGridImage(image) {
  if (typeof window.IntersectionObserver !== "function") {
    void loadGridImage(image);
    return;
  }
  if (!gridImageObserver) {
    gridImageObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        gridImageObserver?.unobserve(entry.target);
        void loadGridImage(entry.target);
      }
    }, { rootMargin: "400px 0px" });
  }
  gridImageObserver.observe(image);
}

async function openImagePreview(category, name) {
  try {
    const data = await apiGet("category_image", { category, name });
    if (!setModalImagePayload(data, name)) throw new Error("图片数据为空");
  } catch (error) {
    console.warn("[gallery] failed to load image preview", category, name, error);
    showMsg("图片预览加载失败", false);
  }
}



function disposeMovePreviews() {
  const gallery = movePreviewGallery;
  movePreviewGallery = null;
  if (gallery) {
    gallery.active = false;
    gallery.observer?.disconnect();
    gallery.queue.length = 0;
    releasePreviewObjectUrls(gallery.urls);
  }
  movePreviewGrid.replaceChildren();
}

function pumpMovePreviews(gallery) {
  // Limit concurrent thumbnail requests even for selections spanning many pages.
  while (gallery.active && gallery.inFlight < 3 && gallery.queue.length) {
    const button = gallery.queue.shift();
    const image = button.querySelector("img");
    const status = button.querySelector(".move-preview-status");
    button.dataset.state = "loading";
    gallery.inFlight += 1;
    void (async () => {
      try {
        const data = await apiGet("category_thumbnail", {
          category: gallery.source, name: button.dataset.name,
        });
        const payload = normalizeImagePayload(data);
        const url = makeBlobUrl(payload.image, payload.contentType);
        if (!url) throw new Error("empty thumbnail");
        if (!gallery.active || movePreviewGallery !== gallery || !button.isConnected) {
          URL.revokeObjectURL(url);
          return;
        }
        gallery.urls.add(url);
        image.src = url;
        image.hidden = false;
        status.hidden = true;
        button.disabled = false;
        button.dataset.state = "loaded";
      } catch (error) {
        if (!gallery.active || movePreviewGallery !== gallery) return;
        status.textContent = "加载失败，点击重试";
        status.hidden = false;
        button.disabled = false;
        button.dataset.state = "failed";
        console.warn("[gallery] move thumbnail load failed", error);
      } finally {
        gallery.inFlight -= 1;
        pumpMovePreviews(gallery);
      }
    })();
  }
}

function queueMovePreview(gallery, button) {
  if (!gallery.active || !["waiting", "failed"].includes(button.dataset.state)) return;
  button.dataset.state = "queued";
  button.disabled = true;
  button.querySelector(".move-preview-status").textContent = "加载中…";
  gallery.queue.push(button);
  pumpMovePreviews(gallery);
}

function renderMovePreviews(names, category) {
  disposeMovePreviews();
  const gallery = {
    source: category, active: true, urls: new Set(),
    queue: [], inFlight: 0, observer: null,
  };
  movePreviewGallery = gallery;
  movePreviewGrid.classList.toggle("single", names.length === 1);
  for (const name of names) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "move-preview-thumb";
    button.dataset.name = name;
    button.dataset.state = "waiting";
    button.disabled = true;
    button.title = "点击放大图片";
    button.setAttribute("aria-label", "放大查看待迁移图片");
    const image = document.createElement("img");
    image.alt = "待迁移图片";
    image.decoding = "async";
    image.hidden = true;
    const status = document.createElement("span");
    status.className = "move-preview-status";
    status.textContent = "等待加载…";
    button.append(image, status);
    button.addEventListener("click", () => {
      if (button.dataset.state === "failed") {
        queueMovePreview(gallery, button);
        return;
      }
      if (button.dataset.state !== "loaded") return;
      moveThumbReturnFocus = button;
      mask.classList.add("over-move");
      void openImagePreview(category, name).then(() => {
        if (!mask.classList.contains("show")) mask.classList.remove("over-move");
      });
    });
    movePreviewGrid.appendChild(button);
    if (typeof window.IntersectionObserver !== "function") {
      queueMovePreview(gallery, button);
    }
  }
  if (typeof window.IntersectionObserver === "function") {
    gallery.observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        gallery.observer?.unobserve(entry.target);
        queueMovePreview(gallery, entry.target);
      }
    }, { root: movePreviewGrid, rootMargin: "120px" });
    for (const button of movePreviewGrid.querySelectorAll(".move-preview-thumb")) {
      gallery.observer.observe(button);
    }
  }
}

function updateMoveCard(card) {
  const name = card.dataset.name;
  const selected = moveSelection.has(name);
  card.classList.toggle("move-selected", moveMode && selected);
  if (moveMode) card.setAttribute("aria-pressed", String(selected));
  else card.removeAttribute("aria-pressed");
  const check = card.querySelector(".move-check");
  const single = card.querySelector(".move-single");
  if (check) {
    check.hidden = !moveMode || currentCat === ALL_CATEGORY;
    check.textContent = selected ? "✓" : "+";
    check.setAttribute("aria-pressed", String(selected));
  }
  if (single) single.hidden = moveMode || currentCat === ALL_CATEGORY;
  const remove = card.querySelector(".del-btn");
  if (remove) remove.hidden = moveMode;
}

function updateMoveSelectionUI() {
  moveModeBtn.textContent = moveMode ? "退出批量移动" : "批量移动";
  moveModeBtn.disabled = currentCat === ALL_CATEGORY;
  moveModeBtn.setAttribute("aria-pressed", String(moveMode));
  moveToolbar.hidden = !moveMode;
  moveCount.textContent = "已选择 " + moveSelection.count + " / 50 张";
  moveOpen.disabled = moveSelection.count === 0 || moveBusy;
  moveClear.disabled = moveSelection.count === 0 || moveBusy;
  moveSelectPage.disabled = moveBusy;
  grid.classList.toggle("move-selecting", moveMode);
  for (const card of grid.querySelectorAll(".grid-item")) updateMoveCard(card);
}

function toggleMoveImage(name) {
  const result = moveSelection.toggle(name);
  if (!result.ok) showMsg(result.error, false);
  updateMoveSelectionUI();
}

function renderMoveTargets() {
  moveTargetSelect.replaceChildren();
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "选择已有分类…";
  moveTargetSelect.appendChild(placeholder);
  for (const category of categories) {
    if (category === moveDialogState?.source) continue;
    const option = document.createElement("option");
    option.value = category;
    option.textContent = category;
    moveTargetSelect.appendChild(option);
  }
}

function setMoveDialogBusy(busy) {
  moveBusy = busy;
  moveCancel.disabled = busy;
  moveContinue.disabled = busy;
  moveTargetSelect.disabled = busy || !!moveDialogState?.ticket;
  moveTargetNew.disabled = busy || !!moveDialogState?.ticket;
  updateMoveSelectionUI();
}

function openMoveDialog(names) {
  if (!currentCat || currentCat === ALL_CATEGORY || moveBusy || !names.length) return;
  moveDialogState = { source: currentCat, names: [...names], ticket: "", target: "" };
  moveDescription.textContent = "从「" + currentCat + "」移动 " + names.length + " 张图片，请核对下方缩略图。";
  moveTargetNew.value = "";
  moveReview.hidden = true;
  moveReview.textContent = "";
  moveContinue.textContent = "预览迁移";
  renderMoveTargets();
  moveMask.hidden = false;
  renderMovePreviews(names, currentCat);
  setMoveDialogBusy(false);
  moveTargetSelect.focus();
}

function closeMoveDialog() {
  if (moveBusy) return;
  const ticket = moveDialogState?.ticket;
  moveDialogState = null;
  moveMask.hidden = true;
  moveReview.hidden = true;
  disposeMovePreviews();
  if (ticket) void apiPost("move_images", { action: "cancel", ticket }).catch(() => {});
}

moveModeBtn.addEventListener("click", () => {
  if (moveBusy || currentCat === ALL_CATEGORY) return;
  moveMode = !moveMode;
  moveSelection.reset(currentCat);
  updateMoveSelectionUI();
});
moveSelectPage.addEventListener("click", () => {
  const names = [...grid.querySelectorAll(".grid-item")].map(card => card.dataset.name);
  const added = moveSelection.addVisible(names);
  updateMoveSelectionUI();
  if (moveSelection.count >= 50 && added < names.length) showMsg("每次最多移动 50 张，可分批操作", false);
});
moveClear.addEventListener("click", () => {
  moveSelection.reset(currentCat);
  updateMoveSelectionUI();
});
moveOpen.addEventListener("click", () => openMoveDialog(moveSelection.names()));
moveCancel.addEventListener("click", closeMoveDialog);
moveMask.addEventListener("click", event => { if (event.target === moveMask) closeMoveDialog(); });
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && !moveMask.hidden && !mask.classList.contains("show")) {
    event.preventDefault();
    closeMoveDialog();
  }
});

moveContinue.addEventListener("click", async () => {
  const state = moveDialogState;
  if (!state || moveBusy) return;
  if (!state.ticket) {
    const target = moveTargetNew.value.trim() || moveTargetSelect.value;
    if (!target) { showMsg("请选择或输入目标分类", false); moveTargetSelect.focus(); return; }
    if (target === state.source) { showMsg("目标分类不能与原分类相同", false); return; }
    setMoveDialogBusy(true);
    moveReview.textContent = "正在检查所选图片、编号与目标分类…";
    moveReview.hidden = false;
    moveContinue.textContent = "正在检查…";
    try {
      const result = await apiPost("move_images", {
        action: "preview", source: state.source, target, names: state.names,
      });
      if (result?.ok !== true || !result.ticket) throw new Error(result?.error || "迁移预览失败");
      if (moveDialogState !== state) return;
      state.ticket = result.ticket;
      state.target = result.target;
      state.remote = result.remote;
      moveReview.textContent = "即将从「" + state.source + "」移动到「" + state.target + "」\n" +
        "共 " + result.count + " 张，图片内容保持不变。\n" +
        (result.remote ? "GitHub 将同步更新图片路径及索引。" : "当前为仅本地迁移。") +
        "\n确认有效期 5 分钟；请再次核对目标分类。";
      moveReview.hidden = false;
      moveContinue.textContent = "确认移动 " + result.count + " 张";
    } catch (error) {
      moveReview.textContent = error.message || "预览失败，请重试。";
      moveContinue.textContent = "重新预览迁移";
      showMsg(moveReview.textContent, false);
    }
    finally { setMoveDialogBusy(false); }
    return;
  }
  const ticket = state.ticket;
  setMoveDialogBusy(true);
  moveContinue.textContent = "正在移动…";
  moveReview.hidden = false;
  moveReview.textContent = "正在将 " + state.names.length + " 张图片移动到「" + state.target + "」。\n" +
    (state.remote ? "正在核对 GitHub 快照并原子更新索引，网络较慢时可能需要等待。" : "正在核对并更新本地图集索引。") +
    "\n操作完成前请勿重复提交。";
  try {
    const result = await apiPost("move_images", { action: "confirm", ticket });
    if (result?.ok !== true) throw new Error(result?.error || "移动失败，请重新预览");
    moveDialogState = null;
    moveMask.hidden = true;
    disposeMovePreviews();
    moveMode = false;
    moveSelection.reset(currentCat);
    clearImageCache(state.source);
    clearImageCache(state.target);
    clearImageCache(ALL_CATEGORY);
    updateMoveSelectionUI();
    showMsg("已移动 " + result.moved + " 张到「" + state.target + "」");
    await Promise.all([loadCats(), refreshAfterImageMutation(
      state.source, state.names, state.target
    )]);
  } catch (error) {
    // Confirm consumes its ticket server-side, even when the transaction failed.
    state.ticket = "";
    moveReview.hidden = false;
    moveReview.textContent = error.message || "移动失败，请检查同步状态。";
    moveContinue.textContent = "重新预览迁移";
    showMsg(moveReview.textContent, false);
  } finally { setMoveDialogBusy(false); }
});

async function finishCategoryDeletion(plan) {
  if (!plan?.ticket) return;
  const result = await apiPost("delete_category", {
    action: "confirm", ticket: plan.ticket,
    confirm_name: plan.empty ? "" : plan.category,
  });
  if (!result?.ok) throw new Error(result?.error || "删除分类失败");
  clearImageCache(plan.category);
  clearImageCache(ALL_CATEGORY);
  if (currentCat === plan.category) currentCat = ALL_CATEGORY;
  currentPage = 1;
  moveMode = false;
  moveSelection.reset("");
  await loadCats();
  await loadImgs();
  updateMoveSelectionUI();
  showMsg(`已删除分类「${plan.category}」` + (result.deleted ? `，移除 ${result.deleted} 张图片` : "（空分类）"));
}

function closeCategoryDeleteDialog() {
  deleteCategoryMask.hidden = true;
  categoryDeletePlan = null;
  deleteCategoryName.value = "";
  deleteCategoryConfirm.disabled = true;
  deleteCategoryBtn.focus();
}

deleteCategoryBtn.addEventListener("click", async () => {
  if (!categories.includes(currentCat) || currentCat === ALL_CATEGORY || categoryDeleteBusy || moveBusy) return;
  categoryDeleteBusy = true;
  deleteCategoryBtn.disabled = true;
  try {
    const plan = await apiPost("delete_category", { action: "preview", category: currentCat });
    if (!plan?.ok) throw new Error(plan?.error || "无法检查分类");
    if (plan.empty) {
      await finishCategoryDeletion(plan);
    } else {
      categoryDeletePlan = plan;
      deleteCategorySummary.textContent = `分类「${plan.category}」中有 ${plan.count} 张图片。删除后这些图片将从${plan.remote ? "本地和 GitHub" : "本地"}移除，不能在页面上直接恢复。`;
      deleteCategoryName.value = "";
      deleteCategoryName.placeholder = plan.category;
      deleteCategoryConfirm.disabled = true;
      deleteCategoryMask.hidden = false;
      deleteCategoryName.focus();
    }
  } catch (error) {
    showMsg(error.message || "删除分类失败", false);
  } finally {
    categoryDeleteBusy = false;
    renderTabs();
  }
});
deleteCategoryName.addEventListener("input", () => {
  deleteCategoryConfirm.disabled = !categoryDeletePlan
    || deleteCategoryName.value !== categoryDeletePlan.category || categoryDeleteBusy;
});
deleteCategoryCancel.addEventListener("click", closeCategoryDeleteDialog);
deleteCategoryConfirm.addEventListener("click", async () => {
  if (!categoryDeletePlan || deleteCategoryBusy
    || deleteCategoryName.value !== categoryDeletePlan.category) return;
  const plan = categoryDeletePlan;
  categoryDeleteBusy = true;
  deleteCategoryConfirm.disabled = true;
  deleteCategoryCancel.disabled = true;
  try {
    const response = await apiPost("delete_category", {
      action: "confirm", ticket: plan.ticket, confirm_name: deleteCategoryName.value,
    });
    if (!response?.ok) throw new Error(response?.error || "删除分类失败");
    // Avoid consuming the same ticket a second time; refresh UI after success.
    categoryDeletePlan = null;
    deleteCategoryMask.hidden = true;
    clearImageCache(plan.category);
    clearImageCache(ALL_CATEGORY);
    if (currentCat === plan.category) currentCat = ALL_CATEGORY;
    moveMode = false;
    moveSelection.reset("");
    currentPage = 1;
    await loadCats();
    await loadImgs();
    updateMoveSelectionUI();
    showMsg(`已删除分类「${plan.category}」，共 ${response.deleted} 张图片`);
  } catch (error) {
    categoryDeletePlan = null;
    deleteCategoryMask.hidden = true;
    showMsg(error.message || "删除分类失败，请重新检查分类", false);
  } finally {
    categoryDeleteBusy = false;
    deleteCategoryCancel.disabled = false;
    renderTabs();
  }
});

async function loadCats() {
  try {
    const data = await apiGet("categories");
    categories = Array.isArray(data.categories) ? data.categories : [];
  } catch (error) {
    categories = [];
    showMsg("分类加载失败，请稍后重试", false);
  }
  renderTabs();
  renderUploadOptions();
  renderAliasCategoryOptions();
  if (moveDialogState) renderMoveTargets();
}

function renderTabs() {
  deleteCategoryBtn.hidden = !categories.includes(currentCat) || currentCat === ALL_CATEGORY;
  deleteCategoryBtn.disabled = categoryDeleteBusy || moveBusy || moveMode;
  tabs.replaceChildren();
  if (!categories.length) {
    const empty = document.createElement("span");
    empty.className = "empty";
    empty.textContent = "暂无分类";
    tabs.appendChild(empty);
    return;
  }
  const entries = [{ label: "全部", key: ALL_CATEGORY }, ...categories.map(name => ({ label: name, key: name }))];
  for (const entry of entries) {
    const tab = document.createElement("button");
    tab.type = "button";
    tab.className = `tab${entry.key === currentCat ? " active" : ""}`;
    tab.textContent = entry.label;
    tab.setAttribute("aria-pressed", String(entry.key === currentCat));
    tab.addEventListener("click", () => {
      currentCat = entry.key;
      currentPage = 1;
      moveMode = false;
      moveSelection.reset(entry.key === ALL_CATEGORY ? "" : entry.key);
      updateMoveSelectionUI();
      renderTabs();
      void loadImgs();
    });
    tabs.appendChild(tab);
  }
}

function replaceCategoryOptions(select, placeholder) {
  const currentValue = select.value;
  select.replaceChildren();
  const firstOption = document.createElement("option");
  firstOption.value = "";
  firstOption.textContent = placeholder;
  select.appendChild(firstOption);
  for (const category of categories) {
    const option = document.createElement("option");
    option.value = category;
    option.textContent = category;
    select.appendChild(option);
  }
  if (categories.includes(currentValue)) select.value = currentValue;
}

function renderUploadOptions() {
  replaceCategoryOptions(upSel, "选择已有分类...");
}

function renderAliasCategoryOptions() {
  replaceCategoryOptions(aliasCategorySelect, "选择已有分类...");
}

function clearImageCache(category = "") {
  for (const key of Object.keys(imgCache)) {
    // Cache keys include [category, page, page size, sort mode].
    if (!category) { delete imgCache[key]; continue; }
    try {
      if (JSON.parse(key)[0] === category) delete imgCache[key];
    } catch {
      delete imgCache[key];
    }
  }
}

function gridImageKey(category, name) {
  return JSON.stringify([category, name]);
}

function removeGridCard(card) {
  const image = card.querySelector("img");
  if (image) {
    gridImageObserver?.unobserve(image);
    revokeGridImageUrl(image);
    image.removeAttribute("src");
  }
  card.remove();
}

// Only confirmed mutations remove cards. The server remains authoritative for
// ordering, totals, pagination and names assigned in the destination category.
async function refreshAfterImageMutation(source, names, target = "") {
  if (currentCat !== source && (!target || currentCat !== target) && currentCat !== ALL_CATEGORY) return;
  const removed = new Set(names);
  for (const card of grid.querySelectorAll(".grid-item")) {
    const image = card.querySelector("img");
    if (image?.dataset.category === source && removed.has(image.dataset.name)) {
      removeGridCard(card);
    }
  }
  await loadImgs({ preserveGrid: true });
}

async function loadImgs({ preserveGrid = false } = {}) {
  const requestId = ++gridRequestId;
  if (!currentCat) {
    releaseGridImageResources();
    grid.innerHTML = '<div class="empty">选择一个分类查看图片</div>';
    pager.hidden = true;
    return;
  }
  const allMode = currentCat === ALL_CATEGORY;
  const cacheKey = JSON.stringify([currentCat, currentPage, perPage, sortMode]);
  if (imgCache[cacheKey]) {
    renderGrid({ ...imgCache[cacheKey], preserveGrid });
    renderPagination();
    return;
  }
  if (!preserveGrid) {
    releaseGridImageResources();
    grid.innerHTML = '<div class="empty">加载中...</div>';
  }
  try {
    const params = {
      page: currentPage,
      per_page: perPage,
      sort: sortMode,
      ...(allMode ? { scope: "all" } : { category: currentCat }),
    };
    const data = await apiGet("category_images", params);
    if (requestId !== gridRequestId) return;
    const images = Array.isArray(data.images) ? data.images : [];
    const total = Number(data.total) || 0;
    totalPages = Math.max(1, Math.ceil(total / perPage));
    if (currentPage > totalPages) {
      currentPage = totalPages;
      await loadImgs({ preserveGrid });
      return;
    }
    imgCache[cacheKey] = { imgs: images, total };
    renderGrid({ ...imgCache[cacheKey], preserveGrid });
    renderPagination();
  } catch (error) {
    if (requestId !== gridRequestId) return;
    if (preserveGrid) {
      showMsg("操作已完成，但列表更新失败，请切换分类或刷新重试", false);
      return;
    }
    releaseGridImageResources();
    grid.innerHTML = '<div class="empty">加载失败，请稍后重试</div>';
    pager.hidden = true;
  }
}

function renderGrid(data) {
  const images = data.imgs;
  grid.classList.toggle("move-selecting", moveMode);
  const scope = currentCat === ALL_CATEGORY ? "all" : "category";
  if (!data.preserveGrid || grid.dataset.scope !== scope) {
    releaseGridImageResources();
    grid.replaceChildren();
    grid.dataset.scope = scope;
  }
  const keyForItem = item => gridImageKey(
    String(item.category || (currentCat === ALL_CATEGORY ? "" : currentCat)),
    String(item.name || "")
  );
  const wanted = new Set(images.map(keyForItem));
  const retained = new Map();
  for (const child of [...grid.children]) {
    const image = child.classList.contains("grid-item") ? child.querySelector("img") : null;
    const key = image && gridImageKey(image.dataset.category, image.dataset.name);
    if (!key || !wanted.has(key) || retained.has(key)) {
      removeGridCard(child);
    } else {
      retained.set(key, child);
    }
  }
  if (!images.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "该分类暂无图片";
    grid.appendChild(empty);
    return;
  }

  let position = 0;
  for (const item of images) {
    const previous = retained.get(keyForItem(item));
    if (previous) {
      const at = grid.children[position] || null;
      if (at !== previous) grid.insertBefore(previous, at);
      updateMoveCard(previous);
      position += 1;
      continue;
    }
    const name = String(item.name || "");
    const itemCategory = String(item.category || (currentCat === ALL_CATEGORY ? "" : currentCat));
    const indexMatch = name.match(/^(\d+)/);
    const imageItem = document.createElement("div");
    imageItem.className = "grid-item";
    imageItem.dataset.name = name;
    imageItem.tabIndex = 0;
    imageItem.setAttribute("role", "button");

    const image = document.createElement("img");
    image.loading = "lazy";
    image.decoding = "async";
    image.alt = itemCategory ? `${itemCategory} / ${name}` : name;
    image.dataset.category = itemCategory;
    image.dataset.name = name;
    image.dataset.loadState = "idle";

    const badge = document.createElement("span");
    badge.className = "badge";
    badge.textContent = `#${indexMatch ? indexMatch[1] : "?"}`;

    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "del-btn";
    deleteButton.textContent = "×";
    deleteButton.setAttribute("aria-label", `删除 ${name}`);
    deleteButton.addEventListener("click", async event => {
      event.stopPropagation();
      if (moveMode) return;
      deleteButton.disabled = true;
      try {
        const category = image.dataset.category;
        const result = await apiPost("delete_image", { category, name });
        if (result?.ok === false) throw new Error(result.error || "删除失败");
        clearImageCache(category);
        clearImageCache(ALL_CATEGORY);
        showMsg(`已删除 ${name}`);
        await refreshAfterImageMutation(category, [name]);
      } catch (error) {
        deleteButton.disabled = false;
        showMsg(error.message || "删除失败", false);
      }
    });

    const moveButton = document.createElement("button");
    moveButton.type = "button";
    moveButton.className = "move-single";
    moveButton.textContent = "移动";
    moveButton.setAttribute("aria-label", "移动 " + name + " 到其他分类");
    moveButton.hidden = moveMode || currentCat === ALL_CATEGORY;
    moveButton.addEventListener("click", event => {
      event.stopPropagation();
      openMoveDialog([name]);
    });
    const checkButton = document.createElement("button");
    checkButton.type = "button";
    checkButton.className = "move-check";
    checkButton.setAttribute("aria-label", "选择 " + name);
    checkButton.hidden = !moveMode || currentCat === ALL_CATEGORY;
    checkButton.addEventListener("click", event => {
      event.stopPropagation();
      toggleMoveImage(name);
    });
    const openPreview = () => {
      if (moveMode) { toggleMoveImage(name); return; }
      void openImagePreview(image.dataset.category, name);
    };
    imageItem.addEventListener("click", openPreview);
    imageItem.addEventListener("keydown", event => {
      if (event.target !== imageItem) return;
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openPreview();
      }
    });

    imageItem.append(image, badge, deleteButton, moveButton, checkButton);
    if (currentCat === ALL_CATEGORY) {
      const categoryChip = document.createElement("span");
      categoryChip.className = "category-chip";
      categoryChip.textContent = itemCategory;
      categoryChip.title = `分类：${itemCategory}`;
      imageItem.appendChild(categoryChip);
    }
    grid.insertBefore(imageItem, grid.children[position] || null);
    position += 1;
    updateMoveCard(imageItem);
    observeGridImage(image);
  }
}

function renderPagination() {
  pager.hidden = totalPages <= 1;
  firstBtn.hidden = currentPage <= 1;
  prevBtn.hidden = currentPage <= 1;
  nextBtn.hidden = currentPage >= totalPages;
  lastBtn.hidden = currentPage >= totalPages;
  pageSel.replaceChildren();
  for (let page = 1; page <= totalPages; page += 1) {
    const option = document.createElement("option");
    option.value = String(page);
    option.textContent = `${page} / ${totalPages}`;
    option.selected = page === currentPage;
    pageSel.appendChild(option);
  }
}

firstBtn.addEventListener("click", () => { currentPage = 1; void loadImgs(); });
prevBtn.addEventListener("click", () => { if (currentPage > 1) currentPage -= 1; void loadImgs(); });
nextBtn.addEventListener("click", () => { if (currentPage < totalPages) currentPage += 1; void loadImgs(); });
lastBtn.addEventListener("click", () => { currentPage = totalPages; void loadImgs(); });
pageSel.addEventListener("change", () => {
  currentPage = Number.parseInt(pageSel.value, 10) || 1;
  void loadImgs();
});
browseSort.addEventListener("change", () => {
  sortMode = browseSort.value;
  currentPage = 1;
  void loadImgs();
});
perPageInput.addEventListener("change", () => {
  let value = Number.parseInt(perPageInput.value, 10);
  if (!Number.isFinite(value)) value = 21;
  perPage = Math.max(1, Math.min(50, value));
  perPageInput.value = String(perPage);
  currentPage = 1;
  clearImageCache();
  void loadImgs();
});
perPageInput.addEventListener("keydown", event => {
  if (event.key === "Enter") perPageInput.dispatchEvent(new Event("change"));
});

dropZone.addEventListener("click", () => { if (!fastUploadRunning) fileInput.click(); });
dropZone.addEventListener("keydown", event => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    if (!fastUploadRunning) fileInput.click();
  }
});
dropZone.addEventListener("dragover", event => {
  event.preventDefault();
  dropZone.classList.add("dragover");
});
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop", event => {
  event.preventDefault();
  dropZone.classList.remove("dragover");
  addFiles(event.dataTransfer.files);
});
fileInput.addEventListener("change", () => {
  addFiles(fileInput.files);
  fileInput.value = "";
});

function addFiles(fileList) {
  if (fastUploadRunning) return;
  for (const file of fileList) {
    if (!file.type.startsWith("image/")) continue;
    pendingFiles.push(file);
  }
  renderPreview();
}

function renderPreview() {
  releasePreviewObjectUrls(uploadPreviewObjectUrls);
  preview.replaceChildren();
  preview.hidden = pendingFiles.length === 0;
  upActions.hidden = pendingFiles.length === 0;
  upCount.textContent = String(pendingFiles.length);
  pendingFiles.forEach((file, index) => {
    const item = document.createElement("div");
    item.className = "preview-item";
    const image = document.createElement("img");
    const objectUrl = URL.createObjectURL(file);
    uploadPreviewObjectUrls.add(objectUrl);
    image.src = objectUrl;
    image.alt = file.name;
    const removeButton = document.createElement("button");
    removeButton.type = "button";
    removeButton.className = "rm";
    removeButton.disabled = fastUploadRunning;
    removeButton.textContent = "×";
    removeButton.setAttribute("aria-label", `移除 ${file.name}`);
    removeButton.addEventListener("click", () => {
      pendingFiles.splice(index, 1);
      renderPreview();
    });
    item.append(image, removeButton);
    preview.appendChild(item);
  });
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.addEventListener("load", () => resolve(String(reader.result).split(",")[1]));
    reader.addEventListener("error", reject);
    reader.readAsDataURL(file);
  });
}

function parseGalleryMatchPath(path) {
  const parts = String(path || "").split("/");
  if (parts.length !== 3 || parts[0] !== "gallery") return null;
  return { category: parts[1], name: parts[2] };
}

function matchText(match, includeSimilarity = true) {
  if (!match) return "未知图片";
  const number = match.number ? `#${match.number}` : String(match.path || "未知图片");
  if (!includeSimilarity) return number;
  const similarity = Number(match.similarity);
  return Number.isFinite(similarity) ? `${number} ${(similarity * 100).toFixed(1)}%` : number;
}

function comparisonMatchMeta(match) {
  const location = parseGalleryMatchPath(match?.path);
  const parts = [];
  let number = match?.number ? `#${match.number}` : "";
  if (!number && location?.name) {
    const numeric = location.name.match(/^(\d+)/);
    if (numeric) number = `#${numeric[1]}`;
  }
  if (number) parts.push(number);
  if (location?.category) parts.push(`分类 ${location.category}`);
  if (location?.name) parts.push(location.name);
  const similarity = Number(match?.similarity);
  if (Number.isFinite(similarity)) parts.push(`相似度 ${(similarity * 100).toFixed(1)}%`);
  return parts.join(" · ") || "图库候选";
}

function openComparisonImage(url, alt) {
  if (!url) return;
  modalImage.src = url;
  modalImage.alt = alt || "图片对比预览";
  mask.classList.add("show");
  closeBtn.focus();
}

function createComparisonCard(label, imageUrl, meta, alt) {
  const card = document.createElement("article");
  card.className = "compare-card";
  const heading = document.createElement("strong");
  heading.className = "compare-label";
  heading.textContent = label;
  card.appendChild(heading);

  if (imageUrl) {
    const image = document.createElement("img");
    image.className = "compare-image";
    image.src = imageUrl;
    image.alt = alt || label;
    image.loading = "eager";
    image.addEventListener("click", () => openComparisonImage(imageUrl, image.alt));
    card.appendChild(image);
  } else {
    const placeholder = document.createElement("div");
    placeholder.className = "compare-image-placeholder";
    placeholder.textContent = "图片暂时无法加载";
    card.appendChild(placeholder);
  }

  const detail = document.createElement("p");
  detail.className = "compare-meta";
  detail.textContent = meta;
  card.appendChild(detail);
  return card;
}

async function renderComparisonRows(matches, candidateFile) {
  compareList.replaceChildren();
  const ownedUrls = [];
  const candidateUrl = candidateFile ? URL.createObjectURL(candidateFile) : "";
  if (candidateUrl) ownedUrls.push(candidateUrl);
  const candidateMeta = candidateFile
    ? `${candidateFile.name} · ${(candidateFile.size / (1024 * 1024)).toFixed(1)} MiB`
    : "待上传图片不可用";

  const rankedMatches = [...(Array.isArray(matches) ? matches : [])].sort((a, b) => {
    const aScore = Number(a?.similarity);
    const bScore = Number(b?.similarity);
    return (Number.isFinite(bScore) ? bScore : 0) - (Number.isFinite(aScore) ? aScore : 0);
  });

  if (!rankedMatches.length) rankedMatches.push(null);
  for (let index = 0; index < rankedMatches.length; index += 1) {
    const match = rankedMatches[index];
    const location = parseGalleryMatchPath(match?.path);
    let libraryUrl = "";
    if (location) {
      try {
        const payload = normalizeImagePayload(await apiGet("category_image", location));
        libraryUrl = makeBlobUrl(payload.image, payload.contentType);
        if (libraryUrl) ownedUrls.push(libraryUrl);
      } catch (error) {
        console.warn("[gallery] failed to load comparison candidate", match?.path, error);
      }
    }

    const row = document.createElement("section");
    row.className = "compare-row";
    const rowTitle = document.createElement("h3");
    rowTitle.textContent = rankedMatches.length > 1 ? `候选 ${index + 1}` : "对比";
    const images = document.createElement("div");
    images.className = "compare-images";
    images.append(
      createComparisonCard("库内图片", libraryUrl, comparisonMatchMeta(match), location?.name || "库内图片"),
      createComparisonCard("待上传图片", candidateUrl, candidateMeta, candidateFile?.name || "待上传图片"),
    );
    row.append(rowTitle, images);
    compareList.appendChild(row);
  }
  return ownedUrls;
}

async function showUploadComparison({ title, matches, candidateFile, allowForce }) {
  compareTitle.textContent = title;
  compareYes.textContent = allowForce ? "仍然上传" : "知道了";
  compareNo.textContent = "跳过";
  compareNo.hidden = !allowForce;
  const ownedUrls = await renderComparisonRows(matches, candidateFile);
  compareMask.classList.add("show");

  return await new Promise(resolve => {
    const finish = value => {
      compareMask.classList.remove("show");
      compareList.replaceChildren();
      compareNo.hidden = false;
      for (const url of ownedUrls) {
        try { URL.revokeObjectURL(url); } catch (error) { /* ignore stale URLs */ }
      }
      resolve(value);
    };
    compareYes.onclick = () => finish(true);
    compareNo.onclick = () => finish(false);
  });
}

async function encodeUploadFile(file) {
  return { name: file.name, data: await fileToBase64(file) };
}

upBtn.addEventListener("click", async () => {
  const category = upInput.value.trim() || upSel.value;
  if (!category) { showMsg("请选择或输入分类", false); return; }
  if (!pendingFiles.length) { showMsg("请选择图片", false); return; }
  upBtn.disabled = true;
  fastUpBtn.disabled = true;
  upBtn.textContent = "上传中...";
  try {
    const byName = new Map(pendingFiles.map(file => [file.name, file]));
    const images = [];
    for (const file of pendingFiles) images.push(await encodeUploadFile(file));
    const result = await apiPost("upload", { category, images });
    if (result?.ok === false) throw new Error(result.error || "上传失败");

    let uploaded = Number(result.count) || 0;
    const keepNames = new Set();
    const rejected = Array.isArray(result.rejected) ? result.rejected : [];

    for (const item of rejected) {
      const candidateFile = byName.get(item.name);
      if (item.reason === "exact_duplicate") {
        await showUploadComparison({
          title: `发现完全重复图片：${matchText(item.exact_match, false)}。这张图片已被拦截，不能强制上传。`,
          matches: item.exact_match ? [item.exact_match] : [],
          candidateFile,
          allowForce: false,
        });
        continue;
      }
      if (item.reason !== "similar" || !item.force_token) {
        if (item.name) keepNames.add(item.name);
        continue;
      }

      const matches = Array.isArray(item.similar_matches) ? item.similar_matches : [];
      const labels = matches.map(match => matchText(match, true)).join("、") || "已有图片";
      const force = await showUploadComparison({
        title: `发现相似图片：${labels}。请对比后确认是否仍然上传。`,
        matches,
        candidateFile,
        allowForce: true,
      });
      if (!force) {
        if (item.name) keepNames.add(item.name);
        continue;
      }

      const forced = await apiPost("upload", { category, force_token: item.force_token });
      if (forced?.ok === false) throw new Error(forced.error || "强制上传失败");
      uploaded += Number(forced.count) || 0;
      const forcedRejected = Array.isArray(forced.rejected) ? forced.rejected : [];
      if (forcedRejected.length) {
        const exact = forcedRejected.find(entry => entry.reason === "exact_duplicate");
        if (exact) {
          await showUploadComparison({
            title: `强制上传前发现完全重复图片：${matchText(exact.exact_match, false)}。完全重复不能绕过。`,
            matches: exact.exact_match ? [exact.exact_match] : [],
            candidateFile,
            allowForce: false,
          });
        } else if (item.name) {
          keepNames.add(item.name);
        }
      }
    }

    pendingFiles = pendingFiles.filter(file => keepNames.has(file.name));
    renderPreview();
    clearImageCache();
    await loadCats();
    if (categories.includes(category)) {
      currentCat = category;
      currentPage = 1;
      renderTabs();
      await loadImgs();
    }
    showMsg(`成功上传 ${uploaded} 张到“${category}”${pendingFiles.length ? `，${pendingFiles.length} 张相似图片已保留` : ""}`);
  } catch (error) {
    showMsg(error.message || "上传失败", false);
  } finally {
    upBtn.disabled = false;
    fastUpBtn.disabled = false;
    upBtn.replaceChildren(document.createTextNode("上传 "), upCount, document.createTextNode(" 张"));
  }
});

function setFastUploadProgress({ batchNumber, totalBatches, uploaded, total, stage }) {
  fastUploadProgress.hidden = false;
  fastUploadProgressBar.max = total;
  fastUploadProgressBar.value = uploaded;
  fastUploadProgressText.textContent = stage === "sending"
    ? `正在上传第 ${batchNumber}/${totalBatches} 批 · 已成功 ${uploaded}/${total} 张`
    : `第 ${batchNumber}/${totalBatches} 批完成 · 已成功 ${uploaded}/${total} 张`;
}

fastUpBtn.addEventListener("click", async () => {
  if (fastUploadRunning || upBtn.disabled || fastUpBtn.disabled) return;
  const category = upInput.value.trim() || upSel.value;
  if (!category) { showMsg("请选择或输入分类", false); return; }
  if (!pendingFiles.length) { showMsg("请选择图片", false); return; }

  const files = [...pendingFiles];
  fastUploadRunning = true;
  upBtn.disabled = true;
  fastUpBtn.disabled = true;
  fileInput.disabled = true;
  upInput.disabled = true;
  upSel.disabled = true;
  fastUpBtn.textContent = "快速分批上传中...";
  // Disable removing thumbnails while the immutable snapshot is being sent.
  preview.querySelectorAll(".rm").forEach(button => { button.disabled = true; });
  fastUploadProgress.hidden = false;
  fastUploadProgressBar.max = files.length;
  fastUploadProgressBar.value = 0;
  fastUploadProgressText.textContent = "正在规划分批上传...";
  let uploadedFiles = [];
  let completedSuccessfully = false;
  try {
    const result = await uploadFastBatches(files, {
      category,
      encodeFile: encodeUploadFile,
      sendBatch: payload => apiPost("fast_upload", payload),
      onProgress: setFastUploadProgress,
    });
    uploadedFiles = result.uploadedFiles;
    // Identify files by File object identity, NOT by filename. Selecting two
    // identical images intentionally uploads both in quick mode.
    const completedSet = new Set(uploadedFiles);
    pendingFiles = pendingFiles.filter(file => !completedSet.has(file));
    if (!result.ok) {
      const status = result.uncertain
        ? "失败批次可能已提交，请核对图库后再重试剩余图片。"
        : "失败批次尚未发送，剩余图片可以重试。";
      fastUploadProgressText.textContent =
        `第 ${result.failedBatch}/${result.totalBatches} 批失败；已确认成功 ${uploadedFiles.length} 张，剩余 ${pendingFiles.length} 张。 ${status}`;
      showMsg(`快速上传中断：${result.error}。已确认成功 ${uploadedFiles.length} 张。`, false);
    } else {
      completedSuccessfully = true;
      fastUploadProgressBar.value = files.length;
      fastUploadProgressText.textContent =
        `上传完成：${uploadedFiles.length} 张，共 ${result.totalBatches} 批（已跳过查重）`;
      showMsg(`快速上传成功：${uploadedFiles.length} 张到“${category}”，共 ${result.totalBatches} 批`);
    }
    if (uploadedFiles.length) {
      clearImageCache();
      try {
        await loadCats();
        if (categories.includes(category)) {
          currentCat = category;
          currentPage = 1;
          renderTabs();
          await loadImgs();
        }
      } catch (refreshError) {
        console.warn("[gallery] fast batches uploaded but refresh failed", refreshError);
      }
    }
  } catch (error) {
    // Planning failures (e.g. a >50 MiB file) occur before any submission.
    fastUploadProgressText.textContent = error.message || "分批准备失败";
    showMsg(error.message || "分批准备失败", false);
  } finally {
    fastUploadRunning = false;
    upBtn.disabled = false;
    fastUpBtn.disabled = false;
    fileInput.disabled = false;
    upInput.disabled = false;
    upSel.disabled = false;
    fastUpBtn.textContent = "快速上传（不查重）";
    // Rebuild the previews only once after the batch loop; uploaded entries
    // disappear and the remaining/uncertain batch is retained in place.
    renderPreview();
  }
});

function parseAliasEntry(entry) {
  const text = String(entry || "");
  const separator = text.indexOf("=");
  if (separator < 0) return { alias: text, category: "" };
  return { alias: text.slice(0, separator), category: text.slice(separator + 1) };
}

function setAliasesDirty(value) {
  aliasesDirty = Boolean(value);
  aliasSaveBtn.disabled = !aliasesDirty;
  aliasDirtyState.textContent = aliasesDirty ? "有未保存的修改" : "所有修改已保存";
  aliasDirtyState.classList.toggle("is-dirty", aliasesDirty);
  aliasDirtyState.classList.toggle("is-saved", !aliasesDirty);
}

function renderAliases() {
  aliasTableBody.replaceChildren();
  aliasSummary.textContent = `${aliases.length} 个昵称`;
  if (!aliases.length) {
    const row = document.createElement("tr");
    row.className = "alias-empty";
    const cell = document.createElement("td");
    cell.colSpan = 4;
    cell.textContent = "还没有分类昵称";
    row.appendChild(cell);
    aliasTableBody.appendChild(row);
    return;
  }

  aliases.forEach((item, index) => {
    const row = document.createElement("tr");
    const aliasCell = document.createElement("td");
    const aliasEditor = document.createElement("input");
    aliasEditor.type = "text";
    aliasEditor.className = "inline-edit";
    aliasEditor.value = item.alias;
    aliasEditor.setAttribute("aria-label", `第 ${index + 1} 个昵称`);
    aliasEditor.addEventListener("input", () => {
      aliases[index].alias = aliasEditor.value;
      setAliasesDirty(true);
    });
    aliasCell.appendChild(aliasEditor);

    const equalsCell = document.createElement("td");
    equalsCell.className = "alias-equals-cell";
    equalsCell.textContent = "=";

    const categoryCell = document.createElement("td");
    const categoryEditor = document.createElement("input");
    categoryEditor.type = "text";
    categoryEditor.className = "inline-edit";
    categoryEditor.value = item.category;
    categoryEditor.setAttribute("aria-label", `第 ${index + 1} 个昵称的真实分类`);
    categoryEditor.addEventListener("input", () => {
      aliases[index].category = categoryEditor.value;
      setAliasesDirty(true);
    });
    categoryCell.appendChild(categoryEditor);

    const actionCell = document.createElement("td");
    actionCell.className = "alias-action-cell";
    const deleteButton = document.createElement("button");
    deleteButton.type = "button";
    deleteButton.className = "alias-delete-btn";
    deleteButton.textContent = "删除";
    deleteButton.setAttribute("aria-label", `删除昵称 ${item.alias || index + 1}`);
    deleteButton.addEventListener("click", () => {
      aliases.splice(index, 1);
      setAliasesDirty(true);
      renderAliases();
    });
    actionCell.appendChild(deleteButton);

    row.append(aliasCell, equalsCell, categoryCell, actionCell);
    aliasTableBody.appendChild(row);
  });
}

function validateAliases() {
  const seen = new Map();
  const rows = [...aliasTableBody.querySelectorAll("tr:not(.alias-empty)")];
  for (let index = 0; index < aliases.length; index += 1) {
    const alias = aliases[index].alias.trim();
    const category = aliases[index].category.trim();
    const editors = rows[index]?.querySelectorAll("input") || [];
    if (!alias) return { message: "昵称不能为空", element: editors[0] || aliasInput };
    if (!category) return { message: "分类不能为空", element: editors[1] || aliasCategoryInput };
    if (seen.has(alias)) return { message: `昵称“${alias}”重复了`, element: editors[0] || aliasInput };
    seen.set(alias, index);
  }
  return null;
}

async function loadAliases(force = false) {
  if (aliasesLoaded && !force) return true;
  aliasAddBtn.disabled = true;
  aliasSaveBtn.disabled = true;
  aliasReloadBtn.disabled = true;
  aliasSummary.textContent = "加载中...";
  try {
    const data = await apiGet("aliases");
    aliases = Array.isArray(data.aliases) ? data.aliases.map(parseAliasEntry) : [];
    aliasesLoaded = true;
    setAliasesDirty(false);
    renderAliases();
    return true;
  } catch (error) {
    aliasSummary.textContent = "加载失败";
    showMsg(error.message || "昵称加载失败，请稍后重试", false);
    return false;
  } finally {
    aliasAddBtn.disabled = !aliasesLoaded;
    aliasSaveBtn.disabled = !aliasesLoaded || !aliasesDirty;
    aliasReloadBtn.disabled = false;
  }
}

aliasAddBtn.addEventListener("click", () => {
  const alias = aliasInput.value.trim();
  const category = aliasCategoryInput.value.trim() || aliasCategorySelect.value;
  if (!alias) { showMsg("请输入昵称", false); aliasInput.focus(); return; }
  if (!category) { showMsg("请选择或输入真实分类", false); aliasCategoryInput.focus(); return; }
  if (aliases.some(item => item.alias.trim() === alias)) {
    showMsg(`昵称“${alias}”已经存在`, false);
    aliasInput.focus();
    return;
  }
  aliases.push({ alias, category });
  aliasInput.value = "";
  aliasCategoryInput.value = "";
  setAliasesDirty(true);
  renderAliases();
  aliasInput.focus();
});

aliasSaveBtn.addEventListener("click", async () => {
  const error = validateAliases();
  if (error) {
    showMsg(error.message, false);
    error.element?.focus();
    return;
  }
  aliases = aliases.map(item => ({ alias: item.alias.trim(), category: item.category.trim() }));
  aliasSaveBtn.disabled = true;
  aliasReloadBtn.disabled = true;
  try {
    const result = await apiPost("aliases/save", {
      aliases: aliases.map(item => `${item.alias}=${item.category}`),
    });
    if (result?.ok === false) throw new Error(result.error || "保存失败");
    setAliasesDirty(false);
    renderAliases();
    showMsg("分类昵称已保存");
  } catch (error) {
    aliasSaveBtn.disabled = false;
    showMsg(error.message || "保存失败，请稍后重试", false);
  } finally {
    aliasReloadBtn.disabled = false;
  }
});

aliasReloadBtn.addEventListener("click", async () => {
  if (aliasesDirty && !window.confirm("尚有未保存的昵称修改，确定重新加载吗？")) return;
  if (await loadAliases(true)) showMsg("分类昵称已重新加载");
});

window.addEventListener("beforeunload", event => {
  releaseGridImageResources();
  releasePreviewObjectUrls(uploadPreviewObjectUrls);
  releasePreviewObjectUrls(syncConflictPreviewUrls);
  releaseModalObjectUrl();
  disposeMovePreviews();
  if (!aliasesDirty) return;
  event.preventDefault();
  event.returnValue = "";
});

function closePreview() {
  const overMove = mask.classList.contains("over-move");
  mask.classList.remove("show", "over-move");
  modalImage.removeAttribute("src");
  releaseModalObjectUrl();
  if (overMove && moveThumbReturnFocus?.isConnected) moveThumbReturnFocus.focus();
  moveThumbReturnFocus = null;
}

closeBtn.addEventListener("click", closePreview);
mask.addEventListener("click", event => { if (event.target === mask) closePreview(); });
document.addEventListener("keydown", event => { if (event.key === "Escape" && mask.classList.contains("show")) closePreview(); });

try {
  await loadCats();
  if (categories.length) {
    currentCat = categories[0];
    renderTabs();
    await loadImgs();
  }
} catch (error) {
  console.error("[gallery]", error);
}
