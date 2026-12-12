import {
  GITHUB_MAX_BLOB_BYTES,
  commitGitHubUploadTransaction,
  exactRemoteMatch,
  similarRemoteMatches,
} from './upload_transaction.mjs';
import { createBase64UploadStream } from './blob_stream.mjs';
import { manifestIndexToTree } from './manifest_tree.mjs';
import { sortBrowseFiles } from './browse_sort.mjs';
import { previewCloudMove, confirmCloudMove } from './move_transaction.mjs';
import { previewCloudCategoryDelete, confirmCloudCategoryDelete } from './delete_category_transaction.mjs';
import { credentialScope, readCredential, writeCredential, DEFAULT_CREDENTIAL_MODE } from './credential_store.mjs';

// ──────────────────────────────────────────────
// Config & State
// ──────────────────────────────────────────────
const LS_KEY = 'airi_gallery_cloud_config';
const ALL_CATEGORY = '\u0000ALL';
const IMAGE_SUFFIXES = new Set(['.bmp','.gif','.jpeg','.jpg','.jfif','.png','.tif','.tiff','.webp']);
const WRITE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const CLOUD_PROXY_BLOB_THRESHOLD_BYTES = 4 * 1024 * 1024;
const CLOUD_PROXY_MAX_RAW_BYTES = 64 * 1024 * 1024;

let config = loadConfig();
let cloudCategoryDeleteBusy = false;
let cloudCategoryDeletePlan = null;
let cloudMoveMode = false;
let cloudMoveBusy = false;
let cloudMoveDialog = null;
const cloudMoveSelected = new Set();
let cloudMovePreviewObserver = null;
let cloudMoveZoomFocus = null;
let state = {
  connected: false,
  categories: [],        // [{name, files: [{path, sha, size}]}]
  currentCat: '',
  currentPage: 1,
  totalPages: 1,
  perPage: 21,
  sortMode: 'time_desc',
  pendingFiles: [],
  shaCache: {},           // path -> sha
  treeFetched: false,
  imageCache: {},         // path -> blob URL
  imageLoadPromises: {},  // path -> in-flight Promise<blob URL>
  imageAbortControllers: {}, // path -> AbortController for cancellable image fetches
  imageCacheEpoch: 0,     // invalidates fetches across repository/config resets
  imageRenderToken: 0,    // prevents stale page renders from mutating the current grid
  activeImagePaths: new Set(),
  previewObjectUrls: {},  // pending upload signature -> blob URL
  galleryIndex: null,      // gallery_index.json perceptual hashes, lazy-loaded
  pendingDeletedPaths: new Set(), // successful deletes hidden until remote tree confirms absence
  syncAbortController: null, // active remote-tree request for the current config
  syncGeneration: 0,      // rejects stale sync completion after config changes
  syncPromise: null,      // same-config syncs share one in-flight request
  syncConfigKey: '',      // identifies the config bound to syncPromise
};

// ──────────────────────────────────────────────
// DOM references
// ──────────────────────────────────────────────
const $ = id => document.getElementById(id);
const statusBar = $('status-bar'), statusText = $('status-text'), statusStats = $('status-stats');
const settingsPanel = $('settings-panel'), settingsBtn = $('settings-btn'), syncBtn = $('sync-btn');
const welcomeCard = $('welcome-card'), uploadCard = $('upload-card'), browseCard = $('browse-card');
const cfgPlatform = $('cfg-platform'), cfgOwner = $('cfg-owner'), cfgRepo = $('cfg-repo');
const cfgBranch = $('cfg-branch'), cfgToken = $('cfg-token'), cfgDefaultGallery = $('cfg-default-gallery');
const saveCfgBtn = $('save-cfg-btn'), testCfgBtn = $('test-cfg-btn');
const cfgCredentialMode = $('cfg-credential-mode'), cfgCredentialHint = $('cfg-credential-hint');
const clearCredentialBtn = $('clear-credential-btn');
const upSel = $('up-sel'), upInput = $('up-input');
const dropZone = $('drop'), fileInput = $('file'), previewEl = $('preview');
const upActions = $('up-actions'), upBtn = $('up-btn'), upCount = $('up-count');
const progressWrap = $('progress-wrap'), progressBar = $('progress-bar'), progressText = $('progress-text');
const tabsEl = $('tabs'), gridEl = $('grid'), browseSort = $('browse-sort');
const cloudMoveModeBtn = $('cloud-move-mode'), cloudMoveToolbar = $('cloud-move-toolbar');
const cloudMoveCount = $('cloud-move-count'), cloudMovePage = $('cloud-move-page');
const cloudMoveClear = $('cloud-move-clear'), cloudMoveOpen = $('cloud-move-open');
const cloudMoveMask = $('cloud-move-mask'), cloudMoveDescription = $('cloud-move-description');
const cloudMovePreviewGrid = $('cloud-move-preview-grid');
const cloudDeleteCategoryBtn = $('cloud-delete-category-btn');
const cloudDeleteCategoryMask = $('cloud-delete-category-mask');
const cloudDeleteCategorySummary = $('cloud-delete-category-summary');
const cloudDeleteCategoryName = $('cloud-delete-category-name');
const cloudDeleteCategoryCancel = $('cloud-delete-category-cancel');
const cloudDeleteCategoryConfirm = $('cloud-delete-category-confirm');
const cloudMoveTarget = $('cloud-move-target'), cloudMoveNew = $('cloud-move-new');
const cloudMoveReview = $('cloud-move-review'), cloudMoveCancel = $('cloud-move-cancel');
const cloudMoveContinue = $('cloud-move-continue');
const pagerEl = $('pager'), prevBtn = $('prev-btn'), nextBtn = $('next-btn');
const firstBtn = $('first-btn'), lastBtn = $('last-btn');
const pageIndicator = $('page-indicator'), perPageInput = $('per-page-input');
const themeBtn = $('theme-btn');
const mask = $('mask'), mimg = $('mimg'), closeBtn = $('close');
const confirmMask = $('confirm-mask'), confirmText = $('confirm-text');
const confirmComparisons = $('confirm-comparisons');
const confirmImg = $('confirm-img');
const confirmYes = $('confirm-yes'), confirmNo = $('confirm-no');

// ──────────────────────────────────────────────
// Config persistence (localStorage)
// ──────────────────────────────────────────────
function persistentConfig(cfg) {
  return {
    platform: cfg.platform,
    owner: cfg.owner,
    repo: cfg.repo,
    branch: cfg.branch,
  };
}

function loadConfig() {
  const defaults = { platform: 'github', owner: 'Lidure', repo: 'airi-gallery-images', branch: 'main' };
  try {
    const raw = localStorage.getItem(LS_KEY);
    const parsed = raw ? JSON.parse(raw) : {};
    const loaded = {
      platform: typeof parsed.platform === 'string' ? parsed.platform : defaults.platform,
      owner: typeof parsed.owner === 'string' ? parsed.owner : defaults.owner,
      repo: typeof parsed.repo === 'string' ? parsed.repo : defaults.repo,
      branch: typeof parsed.branch === 'string' ? parsed.branch : defaults.branch,
    };
    // Never restore legacy tokens that were saved without explicit consent.
    if (raw) localStorage.setItem(LS_KEY, JSON.stringify(persistentConfig(loaded)));
    return { ...loaded, ...readCredential(loaded, () => window.sessionStorage, () => window.localStorage) };
  } catch {
    return { ...defaults, ...readCredential(defaults, () => window.sessionStorage, () => window.localStorage) };
  }
}

function saveConfig(cfg) {
  const saved = writeCredential(cfg, cfg.credentialMode, () => window.sessionStorage, () => window.localStorage);
  config = { ...cfg, credentialMode: saved.credentialMode };
  let preferencesSaved = true;
  try { localStorage.setItem(LS_KEY, JSON.stringify(persistentConfig(cfg))); }
  catch { preferencesSaved = false; }
  return saved.ok && preferencesSaved;
}

function hasReadConfig(cfg = config) {
  return Boolean(cfg.owner && cfg.repo) && (cfg.platform === 'github' || Boolean(cfg.token));
}

function canWrite(cfg = config) {
  return Boolean(cfg.owner && cfg.repo && cfg.token);
}

function useImageProxy() {
  return config.platform === 'github'
    && config.owner === 'Lidure'
    && config.repo === 'airi-gallery-images'
    && (config.branch || 'main') === 'main';
}

function imageProxyUrl(file) {
  const path = file.path.split('/').map(encodeURIComponent).join('/');
  const version = file.sha ? `?v=${encodeURIComponent(file.sha)}` : '';
  return `/__gallery-image/${path}${version}`;
}

function requireWriteAccess(cfg = config) {
  if (canWrite(cfg)) return true;
  toast('当前为只读模式，上传或删除需要有效 Token', false);
  // 鍙妯″紡
  return false;
}

function fillConfigUI() {
  cfgPlatform.value = config.platform || 'github';
  cfgOwner.value = config.owner || 'Lidure';
  cfgRepo.value = config.repo || 'airi-gallery-images';
  cfgBranch.value = config.branch || 'main';
  cfgToken.value = config.token || '';
  cfgCredentialMode.value = config.credentialMode || DEFAULT_CREDENTIAL_MODE;
  updateCredentialHint();
  const builtin = cfgDefaultGallery.querySelector("option[value='builtin']");
  cfgDefaultGallery.value = config.platform === builtin.dataset.platform
    && config.owner === builtin.dataset.owner
    && config.repo === builtin.dataset.repo
    && (config.branch || 'main') === builtin.dataset.branch ? 'builtin' : 'custom';
}

// ──────────────────────────────────────────────
// Toast & Confirm
// ──────────────────────────────────────────────
function toast(text, ok = true) {
  const old = document.querySelector('.toast');
  if (old) old.remove();
  const el = document.createElement('div');
  el.className = 'toast ' + (ok ? 'toast-ok' : 'toast-err');
  el.textContent = (ok ? '✨ ' : '💦 ') + text;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

function cloudComparisonMeta(match) {
  const parts = [];
  const number = match?.number || getImageIndex(match?.path || '');
  if (number) parts.push(`#${number}`);
  const pathParts = String(match?.path || '').split('/');
  if (pathParts.length >= 3) {
    parts.push(`分类 ${pathParts[1]}`);
    parts.push(pathParts.slice(2).join('/'));
  }
  const similarity = Number(match?.similarity);
  if (Number.isFinite(similarity)) parts.push(`相似度 ${(similarity * 100).toFixed(1)}%`);
  return parts.join(' · ') || '图库候选';
}

function openConfirmComparisonImage(url, alt) {
  if (!url) return;
  mimg.onerror = null;
  mimg.src = url;
  mimg.alt = alt || '图片对比预览';
  mask.classList.add('show');
}

function createConfirmComparisonCard(label, imageUrl, meta, alt) {
  const card = document.createElement('article');
  card.className = 'compare-card';
  const heading = document.createElement('strong');
  heading.className = 'compare-label';
  heading.textContent = label;
  card.appendChild(heading);
  if (imageUrl) {
    const image = document.createElement('img');
    image.className = 'compare-image';
    image.src = imageUrl;
    image.alt = alt || label;
    image.addEventListener('click', () => openConfirmComparisonImage(imageUrl, image.alt));
    card.appendChild(image);
  } else {
    const placeholder = document.createElement('div');
    placeholder.className = 'compare-image-placeholder';
    placeholder.textContent = '图片暂时无法加载';
    card.appendChild(placeholder);
  }
  const detail = document.createElement('p');
  detail.className = 'compare-meta';
  detail.textContent = meta;
  card.appendChild(detail);
  return card;
}

function renderConfirmComparisons(comparisonRows) {
  confirmComparisons.replaceChildren();
  const rows = Array.isArray(comparisonRows) ? comparisonRows : [];
  confirmComparisons.classList.toggle('is-hidden', rows.length === 0);
  rows.forEach((rowData, index) => {
    const match = rowData.match || {};
    const candidateItem = rowData.candidateItem;
    const row = document.createElement('section');
    row.className = 'compare-row';
    const rowTitle = document.createElement('h3');
    rowTitle.textContent = rows.length > 1 ? `候选 ${index + 1}` : '对比';
    const images = document.createElement('div');
    images.className = 'compare-images';
    const candidateMeta = candidateItem?.file
      ? `${candidateItem.file.name} · ${formatMiB(candidateItem.file.size)}`
      : '待上传图片不可用';
    images.append(
      createConfirmComparisonCard('库内图片', rowData.libraryUrl || '', cloudComparisonMeta(match), match.path || '库内图片'),
      createConfirmComparisonCard('待上传图片', rowData.candidateUrl || '', candidateMeta, candidateItem?.file?.name || '待上传图片'),
    );
    row.append(rowTitle, images);
    confirmComparisons.appendChild(row);
  });
}

async function buildConfirmComparisonRows(matches, candidateItem) {
  let candidateUrl = candidateItem ? state.previewObjectUrls[candidateItem.signature] : '';
  if (!candidateUrl && candidateItem?.file) {
    candidateUrl = URL.createObjectURL(candidateItem.file);
    state.previewObjectUrls[candidateItem.signature] = candidateUrl;
  }
  const rankedMatches = [...(Array.isArray(matches) ? matches : [])].sort((a, b) => {
    const aScore = Number(a?.similarity);
    const bScore = Number(b?.similarity);
    return (Number.isFinite(bScore) ? bScore : 0) - (Number.isFinite(aScore) ? aScore : 0);
  });
  const rows = [];
  for (const match of rankedMatches) {
    let libraryUrl = '';
    try { libraryUrl = await previewUrlForPath(match.path); } catch {}
    rows.push({ match, libraryUrl, candidateItem, candidateUrl });
  }
  return rows;
}

function confirm2(text, options = {}) {
  return new Promise(resolve => {
    const {
      imageUrl = '', comparisonRows = [], yesText = '确认', noText = '取消', hideNo = false,
    } = options;
    confirmText.textContent = text;
    confirmYes.textContent = yesText;
    confirmNo.textContent = noText;
    confirmNo.classList.toggle('is-hidden', hideNo);
    renderConfirmComparisons(comparisonRows);
    if (comparisonRows.length) {
      confirmImg.removeAttribute('src');
      confirmImg.classList.add('is-hidden');
    } else if (imageUrl) {
      confirmImg.src = imageUrl;
      confirmImg.classList.remove('is-hidden');
    } else {
      confirmImg.removeAttribute('src');
      confirmImg.classList.add('is-hidden');
    }
    confirmMask.classList.add('show');
    const finish = value => {
      confirmMask.classList.remove('show');
      confirmNo.classList.remove('is-hidden');
      confirmYes.textContent = '确认';
      confirmNo.textContent = '取消';
      confirmImg.removeAttribute('src');
      confirmComparisons.replaceChildren();
      confirmComparisons.classList.add('is-hidden');
      if (imageUrl) revokeObjectUrl(imageUrl);
      for (const row of comparisonRows) revokeObjectUrl(row.libraryUrl);
      resolve(value);
    };
    confirmYes.onclick = () => finish(true);
    confirmNo.onclick = () => finish(false);
  });
}

// ──────────────────────────────────────────────
// Concurrency pool & retry helpers
// ──────────────────────────────────────────────
function createPool(maxConcurrent) {
  let active = 0;
  const queue = [];
  function next() {
    if (queue.length > 0 && active < maxConcurrent) {
      active++;
      const { fn, resolve, reject } = queue.shift();
      fn().then(resolve, reject).finally(() => { active--; next(); });
    }
  }
  return function run(fn) {
    return new Promise((resolve, reject) => {
      queue.push({ fn, resolve, reject });
      next();
    });
  };
}
const imagePool = createPool(4);

function revokeObjectUrl(url) {
  if (typeof url !== 'string' || !url.startsWith('blob:')) return;
  try { URL.revokeObjectURL(url); } catch {}
}

function clearImageCache() {
  state.imageCacheEpoch++;
  state.imageRenderToken++;
  state.activeImagePaths.clear();
  for (const [path, controller] of Object.entries(state.imageAbortControllers)) {
    try { controller.abort(); } catch {}
    delete state.imageAbortControllers[path];
  }
  for (const [path, url] of Object.entries(state.imageCache)) {
    revokeObjectUrl(url);
    delete state.imageCache[path];
  }
  for (const path of Object.keys(state.imageLoadPromises)) {
    delete state.imageLoadPromises[path];
  }
}

function pruneImageCache(keepPaths = new Set()) {
  state.activeImagePaths = new Set(keepPaths);
  for (const [path, controller] of Object.entries(state.imageAbortControllers)) {
    if (keepPaths.has(path)) continue;
    try { controller.abort(); } catch {}
    delete state.imageAbortControllers[path];
    delete state.imageLoadPromises[path];
  }
  for (const [path, url] of Object.entries(state.imageCache)) {
    if (keepPaths.has(path)) continue;
    revokeObjectUrl(url);
    delete state.imageCache[path];
  }
}

async function getImageObjectUrl(file) {
  const path = file.path;
  const cached = state.imageCache[path];
  if (cached) return cached;
  const inflight = state.imageLoadPromises[path];
  if (inflight) return inflight;

  const epoch = state.imageCacheEpoch;
  const controller = new AbortController();
  const promise = (async () => {
    const buffer = await getFileContent(path, { signal: controller.signal });
    const blobUrl = URL.createObjectURL(new Blob([buffer], { type: imageMime(path) }));
    if (epoch !== state.imageCacheEpoch || !state.activeImagePaths.has(path)) {
      revokeObjectUrl(blobUrl);
      return '';
    }
    state.imageCache[path] = blobUrl;
    return blobUrl;
  })();
  state.imageAbortControllers[path] = controller;
  state.imageLoadPromises[path] = promise;
  try {
    return await promise;
  } finally {
    if (state.imageLoadPromises[path] === promise) delete state.imageLoadPromises[path];
    if (state.imageAbortControllers[path] === controller) delete state.imageAbortControllers[path];
  }
}

function clearPreviewObjectUrls() {
  for (const [signature, url] of Object.entries(state.previewObjectUrls)) {
    revokeObjectUrl(url);
    delete state.previewObjectUrls[signature];
  }
}

function reconcilePreviewObjectUrls() {
  const active = new Set(state.pendingFiles.map(item => item.signature));
  for (const [signature, url] of Object.entries(state.previewObjectUrls)) {
    if (active.has(signature)) continue;
    revokeObjectUrl(url);
    delete state.previewObjectUrls[signature];
  }
  for (const item of state.pendingFiles) {
    if (!state.previewObjectUrls[item.signature]) {
      state.previewObjectUrls[item.signature] = URL.createObjectURL(item.file);
    }
  }
}

async function withRetry(fn, maxRetries = 2) {
  let lastErr;
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try { return await fn(); }
    catch (err) {
      lastErr = err;
      if (err?.name === 'AbortError') throw err;
      const msg = err.message || '';
      if (msg.includes('认证失败') || msg.includes('认证')) break;
      if (attempt < maxRetries) {
        await new Promise(r => setTimeout(r, 800 * Math.pow(2, attempt)));
      }
    }
  }
  throw lastErr;
}

// ──────────────────────────────────────────────
// GitHub / Gitee API
// ──────────────────────────────────────────────
function encodeRepoPath(path) {
  return String(path || '').split('/').map(encodeURIComponent).join('/');
}

function rawImageUrl(file, cfg = config) {
  if (cfg.platform === 'gitee') return '';
  const owner = encodeURIComponent(cfg.owner || '');
  const repo = encodeURIComponent(cfg.repo || '');
  const branch = (cfg.branch || 'main').split('/').map(encodeURIComponent).join('/');
  const path = encodeRepoPath(typeof file === 'string' ? file : file?.path || '');
  if (!owner || !repo || !path) return '';
  return `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/${path}`;
}

function apiBase(cfg = config) {
  return cfg.platform === 'gitee'
    ? 'https://gitee.com/api/v5'
    : 'https://api.github.com';
}

function authHeaders(cfg = config) {
  if (cfg.platform === 'gitee') {
    return { 'Content-Type': 'application/json' };
  }
  const headers = { 'Accept': 'application/vnd.github.v3+json' };
  if (cfg.token) headers.Authorization = `token ${cfg.token}`;
  return headers;
}

function authParams(url, cfg = config) {
  if (cfg.platform === 'gitee') {
    if (cfg.token) url.searchParams.set('access_token', cfg.token);
  }
}

async function ghRequest(method, path, { body = null, params = {}, cfg = config, signal = null } = {}) {
  if (WRITE_METHODS.has(method) && !canWrite(cfg)) {
    requireWriteAccess(cfg);
    throw new Error('写入需要有效 Token');
  }
  const url = new URL(apiBase(cfg) + path);
  authParams(url, cfg);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);

  const opts = { method, headers: authHeaders(cfg), signal };
  if (body) {
    opts.body = JSON.stringify(body);
    if (!opts.headers['Content-Type']) opts.headers['Content-Type'] = 'application/json';
  }

  const resp = await fetch(url.toString(), opts);

  let data = null;
  if (resp.status !== 204 && resp.status !== 205) {
    try { data = await resp.json(); } catch { data = null; }
  }

  const throwRequestError = (message, details = {}) => {
    const err = new Error(message);
    err.status = resp.status;
    err.data = data;
    Object.assign(err, details);
    throw err;
  };

  const rateLimited = !resp.ok && (resp.status === 429
    || resp.headers.get('x-ratelimit-remaining') === '0'
    || /rate limit/i.test(data?.message || ''));
  if (rateLimited) {
    const retryAfterSeconds = Number(resp.headers.get('retry-after') || 0);
    const retryAfterMs = Math.min(10_000, Math.max(250, retryAfterSeconds * 1000 || 1000));
    throwRequestError('API 请求频率超限，请稍后重试', { retryable: true, retryAfterMs });
  }
  if (resp.status === 401 || resp.status === 403) {
    throwRequestError('认证失败，请检查 Token');
  }
  if (!resp.ok) {
    const fallback = resp.status === 409
      ? '仓库为空或冲突，请先在仓库中创建一个初始 commit'
      : `HTTP ${resp.status}`;
    throwRequestError(data?.message || fallback);
  }
  return { status: resp.status, data };
}

async function getPublicManifestTree(cfg = config, { signal = null } = {}) {
  const owner = encodeURIComponent(cfg.owner);
  const repo = encodeURIComponent(cfg.repo);
  const branch = (cfg.branch || 'main').split('/').map(encodeURIComponent).join('/');
  const rawUrl = `https://raw.githubusercontent.com/${owner}/${repo}/${branch}/gallery/gallery_index.json`;
  const resp = await fetch(rawUrl, {
    signal,
    cache: 'no-store',
    headers: { Accept: 'application/json' },
  });
  if (!resp.ok) throw new Error(`公开图库索引不可用：HTTP ${resp.status}`);
  let indexData;
  try { indexData = await resp.json(); }
  catch { throw new Error('公开图库索引格式无效'); }
  return manifestIndexToTree(indexData);
}

async function getTree(cfg = config, { signal = null } = {}) {
  const owner = cfg.owner, repo = cfg.repo, branch = cfg.branch || 'main';

  if (cfg.platform === 'github' && !cfg.token) {
    try {
      return await getPublicManifestTree(cfg, { signal });
    } catch (error) {
      if (error?.name === 'AbortError') throw error;
      console.warn('[Gallery] 公开图库索引读取失败，回退匿名 GitHub API:', error?.message || error);
    }
  }

  if (cfg.platform === 'gitee') {
    const { data: branchData } = await ghRequest('GET', `/repos/${owner}/${repo}/branches/${branch}`, { cfg, signal });
    const sha = branchData?.commit?.sha;
    if (!sha) throw new Error('无法获取分支信息');
    const { data } = await ghRequest('GET', `/repos/${owner}/${repo}/git/trees/${sha}`, {
      params: { recursive: '1' }, cfg, signal,
    });
    return (data?.tree || []).filter(e => e.type === 'blob').map(e => ({
      path: e.path, sha: e.sha, size: e.size || 0
    }));
  } else {
    const { data } = await ghRequest('GET', `/repos/${owner}/${repo}/git/trees/${branch}`, {
      params: { recursive: '1' }, cfg, signal,
    });
    if (data?.truncated) console.warn('文件树被截断');
    return (data?.tree || []).filter(e => e.type === 'blob').map(e => ({
      path: e.path, sha: e.sha, size: e.size || 0
    }));
  }
}

async function getFileContent(path, { signal = null, cfg = config } = {}) {
  const branch = cfg.branch || 'main';
  const encodedPath = encodeRepoPath(path);

  // GitHub: prefer raw CDN (no API rate limit, faster, no auth needed for public repos)
  if (cfg.platform !== 'gitee') {
    const rawUrl = `https://raw.githubusercontent.com/${cfg.owner}/${cfg.repo}/${branch}/${encodedPath}`;
    // No Authorization header — public repos don't need it, and sending one
    // triggers a CORS preflight that raw.githubusercontent.com doesn't support well.
    try {
      const resp = await fetch(rawUrl, { signal });
      if (resp.ok) {
        return await resp.arrayBuffer();
      }
    } catch (e) {
      if (e?.name === 'AbortError') throw e;
      console.warn(`[Gallery] CDN fetch failed for ${path}:`, e.message);
    }
    // Fallback: try Contents API (handles private repos & case-insensitive owner)
    try {
      const { data } = await ghRequest('GET', `/repos/${cfg.owner}/${cfg.repo}/contents/${encodedPath}`, {
        params: { ref: branch }, cfg, signal
      });
      if (data?.sha) state.shaCache[path] = data.sha;
      if (data?.content) {
        const bin = atob(data.content.replace(/\n/g, ''));
        const arr = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
        return arr.buffer;
      }
      if (data?.download_url) {
        const r = await fetch(data.download_url, { signal });
        if (r.ok) return await r.arrayBuffer();
      }
    } catch (e) {
      if (e?.name === 'AbortError') throw e;
      console.warn(`[Gallery] API fallback failed for ${path}:`, e.message);
    }
    throw new Error('无法获取文件内容');
  }

  // Gitee: use API (no raw CDN equivalent)
  const { data } = await ghRequest('GET', `/repos/${cfg.owner}/${cfg.repo}/contents/${encodedPath}`, {
    params: { ref: branch }, cfg, signal
  });
  if (data?.sha) state.shaCache[path] = data.sha;
  if (data?.content) {
    const bin = atob(data.content.replace(/\n/g, ''));
    const arr = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
    return arr.buffer;
  }
  if (data?.download_url) {
    const resp = await fetch(data.download_url, { signal });
    if (resp.ok) return await resp.arrayBuffer();
  }
  throw new Error('无法获取文件内容');
}

async function putFile(path, contentB64, message) {
  if (!requireWriteAccess()) throw new Error('写入需要有效 Token');
  const branch = config.branch || 'main';
  const existingSha = state.shaCache[path];
  const body = { message, content: contentB64, branch };

  if (config.platform === 'gitee') {
    if (existingSha) {
      body.sha = existingSha;
      const { data } = await ghRequest('PUT', `/repos/${config.owner}/${config.repo}/contents/${path}`, { body });
      const newSha = data?.content?.sha;
      if (newSha) state.shaCache[path] = newSha;
      return data;
    } else {
      const { data } = await ghRequest('POST', `/repos/${config.owner}/${config.repo}/contents/${path}`, { body });
      const newSha = data?.content?.sha;
      if (newSha) state.shaCache[path] = newSha;
      return data;
    }
  } else {
    if (existingSha) body.sha = existingSha;
    const { data } = await ghRequest('PUT', `/repos/${config.owner}/${config.repo}/contents/${path}`, { body });
    const newSha = data?.content?.sha;
    if (newSha) state.shaCache[path] = newSha;
    return data;
  }
}

async function deleteFile(path, message) {
  if (!requireWriteAccess()) throw new Error('写入需要有效 Token');
  const branch = config.branch || 'main';
  const sha = state.shaCache[path];
  if (!sha) {
    console.warn(`SHA not cached for ${path}, skip delete`);
    return;
  }
  const body = { message, sha, branch };
  await ghRequest('DELETE', `/repos/${config.owner}/${config.repo}/contents/${path}`, { body });
  delete state.shaCache[path];
}

const GALLERY_INDEX_PATH = 'gallery/gallery_index.json';
const GALLERY_INDEX_ALGORITHM = 'dhash64-nn-white-v1';

function bytesToBase64(bytes) {
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function textToBase64(text) {
  return bytesToBase64(new TextEncoder().encode(text));
}

function imageEntriesFromTree(tree) {
  return tree.filter(entry => {
    const parts = entry.path.split('/');
    if (parts.length !== 3 || parts[0] !== 'gallery') return false;
    const ext = entry.path.substring(entry.path.lastIndexOf('.')).toLowerCase();
    return IMAGE_SUFFIXES.has(ext);
  });
}

function imageMime(path) {
  const ext = path.substring(path.lastIndexOf('.')).toLowerCase();
  return ({
    '.png':'image/png', '.jpg':'image/jpeg', '.jpeg':'image/jpeg', '.jfif':'image/jpeg',
    '.gif':'image/gif', '.webp':'image/webp', '.bmp':'image/bmp', '.tif':'image/tiff', '.tiff':'image/tiff'
  })[ext] || 'image/png';
}

async function perceptualHash(blob) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(blob, {
      resizeWidth: 9,
      resizeHeight: 8,
      resizeQuality: 'pixelated',
    });
  } catch (resizeError) {
    // Older browsers reject resize options; preserve upload usability with the
    // original decode path, then downsample through the existing canvas logic.
    bitmap = await createImageBitmap(blob);
  }
  try {
    const canvas = document.createElement('canvas');
    canvas.width = 9; canvas.height = 8;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, 9, 8);
    ctx.drawImage(bitmap, 0, 0, 9, 8);
    const data = ctx.getImageData(0, 0, 9, 8).data;
    let bits = 0n;
    for (let y = 0; y < 8; y++) {
      const gray = [];
      for (let x = 0; x < 9; x++) {
        const p = (y * 9 + x) * 4;
        gray.push(Math.floor((299 * data[p] + 587 * data[p + 1] + 114 * data[p + 2]) / 1000));
      }
      for (let x = 0; x < 8; x++) {
        bits = (bits << 1n) | (gray[x] > gray[x + 1] ? 1n : 0n);
      }
    }
    return bits.toString(16).padStart(16, '0');
  } finally {
    bitmap.close();
  }
}

function normalizeGalleryIndex(payload, remotePaths) {
  const result = {};
  const files = payload && typeof payload === 'object' ? payload.files : null;
  if (!files || typeof files !== 'object') return result;
  for (const [path, entry] of Object.entries(files)) {
    if (!remotePaths.has(path)) continue;
    const phash = String(entry?.perceptual_hash || '').toLowerCase();
    if (/^[0-9a-f]{16}$/.test(phash)) result[path] = phash;
  }
  return result;
}

function galleryIndexBase64(index) {
  const payload = {
    version: 1,
    algorithm: GALLERY_INDEX_ALGORITHM,
    files: Object.fromEntries(Object.entries(index).sort(([a], [b]) => a.localeCompare(b)).map(
      ([path, perceptual_hash]) => [path, { perceptual_hash }]
    )),
  };
  return textToBase64(JSON.stringify(payload));
}

async function saveGalleryIndex(index) {
  await putFile(
    GALLERY_INDEX_PATH,
    galleryIndexBase64(index),
    'Update gallery perceptual index'
  );
  state.galleryIndex = { ...index };
}

async function ensureGalleryIndex(tree, category) {
  const images = imageEntriesFromTree(tree);
  const remotePaths = new Set(images.map(entry => entry.path));
  let index = {};
  const manifestEntry = tree.find(entry => entry.path === GALLERY_INDEX_PATH);
  if (manifestEntry) {
    try {
      const buffer = await getFileContent(GALLERY_INDEX_PATH);
      const payload = JSON.parse(new TextDecoder().decode(buffer));
      index = normalizeGalleryIndex(payload, remotePaths);
    } catch (e) {
      throw new Error(`感知查重索引读取失败：${e.message}`);
    }
  }

  const missing = images.filter(entry => (
    entry.path.startsWith(`gallery/${category}/`) && !index[entry.path]
  ));
  if (missing.length) {
    progressText.textContent = `首次补全相似查重索引 0 / ${missing.length}...`;
    for (let i = 0; i < missing.length; i++) {
      const entry = missing[i];
      const buffer = await getFileContent(entry.path);
      index[entry.path] = await perceptualHash(new Blob([buffer], { type: imageMime(entry.path) }));
      progressText.textContent = `首次补全相似查重索引 ${i + 1} / ${missing.length}...`;
    }
    if (!canWrite()) throw new Error('远程感知查重索引尚未建立，当前只读连接无法保存索引');
    if (config.platform === 'gitee') await saveGalleryIndex(index);
    else state.galleryIndex = { ...index };
  } else {
    state.galleryIndex = { ...index };
  }
  return index;
}

async function previewUrlForPath(path) {
  for (const cat of state.categories) {
    const file = cat.files.find(item => item.path === path);
    if (file && useImageProxy()) return imageProxyUrl(file);
  }
  const buffer = await getFileContent(path);
  return URL.createObjectURL(new Blob([buffer], { type: imageMime(path) }));
}

// ──────────────────────────────────────────────
// Category & file parsing from tree
// ──────────────────────────────────────────────
function parseCategories(tree) {
  const catMap = {};
  for (const entry of tree) {
    const parts = entry.path.split('/');
    if (parts.length < 3 || parts[0] !== 'gallery') continue;
    const cat = parts[1];
    const fileName = parts.slice(2).join('/');
    const ext = fileName.substring(fileName.lastIndexOf('.')).toLowerCase();
    if (!IMAGE_SUFFIXES.has(ext)) continue;
    if (!catMap[cat]) catMap[cat] = [];
    catMap[cat].push(entry);
  }
  // Sort files within each category by name (numeric order)
  const result = [];
  for (const [name, files] of Object.entries(catMap)) {
    files.sort((a, b) => {
      const na = getImageIndex(a.path);
      const nb = getImageIndex(b.path);
      if (na !== nb) return na - nb;
      return a.path.localeCompare(b.path);
    });
    result.push({ name, files });
  }
  result.sort((a, b) => a.name.localeCompare(b.name));
  return result;
}

function getImageIndex(path) {
  const fileName = path.split('/').pop() || '';
  const stem = fileName.includes('.') ? fileName.substring(0, fileName.lastIndexOf('.')) : fileName;
  return /^\d+$/.test(stem) ? parseInt(stem, 10) : 0;
}

function getNextIndex() {
  let max = 0;
  for (const cat of state.categories) {
    for (const f of cat.files) {
      const num = getImageIndex(f.path);
      if (num > max) max = num;
    }
  }
  return max + 1;
}


// ──────────────────────────────────────────────
// Cloud image moves: select, preview thumbnails, then atomic GitHub ref update.
// ──────────────────────────────────────────────
function cloudMoveAllowed() {
  // Moving across multiple source categories requires separate transactions.
  if (state.currentCat === ALL_CATEGORY) return false;
  return config.platform === 'github' && canWrite() && state.connected;
}
function cloudMoveReset() {
  cloudMoveSelected.clear();
  cloudMoveMode = false;
  cloudMoveRefreshUI();
}
function cloudMoveRefreshUI() {
  const allowed = cloudMoveAllowed();
  cloudMoveModeBtn.classList.toggle('is-hidden', !allowed);
  cloudMoveModeBtn.textContent = cloudMoveMode ? '退出批量移动' : '批量移动';
  cloudMoveModeBtn.setAttribute('aria-pressed', String(cloudMoveMode));
  cloudMoveToolbar.classList.toggle('is-hidden', !allowed || !cloudMoveMode);
  cloudMoveCount.textContent = '已选择 ' + cloudMoveSelected.size + ' / 50 张';
  cloudMoveOpen.disabled = cloudMoveBusy || cloudMoveSelected.size === 0;
  cloudMovePage.disabled = cloudMoveBusy;
  cloudMoveClear.disabled = cloudMoveBusy || cloudMoveSelected.size === 0;
  cloudMoveModeBtn.disabled = cloudMoveBusy;
  gridEl.classList.toggle('cloud-move-selecting', cloudMoveMode);
  for (const card of gridEl.querySelectorAll('.grid-item[data-path]')) {
    const chosen = cloudMoveSelected.has(card.dataset.path);
    card.classList.toggle('cloud-move-selected', cloudMoveMode && chosen);
    card.querySelector('.cloud-move-check')?.setAttribute('aria-pressed', String(chosen));
    const check = card.querySelector('.cloud-move-check');
    if (check) check.textContent = chosen ? '✓' : '+';
  }
}
function cloudMoveToggle(path) {
  if (cloudMoveBusy || !cloudMoveAllowed()) return;
  if (cloudMoveSelected.has(path)) cloudMoveSelected.delete(path);
  else if (cloudMoveSelected.size < 50) cloudMoveSelected.add(path);
  else toast('每次最多移动 50 张，请分批操作', false);
  cloudMoveRefreshUI();
}
function addCloudMoveControls(card, file) {
  if (!cloudMoveAllowed()) return;
  card.dataset.path = file.path;
  const single = document.createElement('button');
  single.type = 'button';
  single.className = 'cloud-move-single';
  single.textContent = '移动';
  single.setAttribute('aria-label', '移动此图片');
  single.addEventListener('click', event => {
    event.stopPropagation();
    openCloudMoveDialog([file.path]);
  });
  const select = document.createElement('button');
  select.type = 'button';
  select.className = 'cloud-move-check';
  select.textContent = cloudMoveSelected.has(file.path) ? '✓' : '+';
  select.setAttribute('aria-label', '选择此图片进行移动');
  select.setAttribute('aria-pressed', String(cloudMoveSelected.has(file.path)));
  select.addEventListener('click', event => {
    event.stopPropagation();
    cloudMoveToggle(file.path);
  });
  card.append(single, select);
  cloudMoveRefreshUI();
}
function cloudMoveTargets() {
  cloudMoveTarget.replaceChildren();
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = '选择已有分类...';
  cloudMoveTarget.appendChild(placeholder);
  for (const category of state.categories) {
    if (category.name === cloudMoveDialog?.source) continue;
    const option = document.createElement('option');
    option.value = category.name;
    option.textContent = category.name;
    cloudMoveTarget.appendChild(option);
  }
}
function cloudMoveSetBusy(busy) {
  cloudMoveBusy = busy;
  cloudMoveCancel.disabled = busy;
  cloudMoveContinue.disabled = busy;
  cloudMoveTarget.disabled = busy || !!cloudMoveDialog?.plan;
  cloudMoveNew.disabled = busy || !!cloudMoveDialog?.plan;
  cloudMoveRefreshUI();
}
function cloudMovePictures(dialog) {
  cloudMovePreviewObserver?.disconnect();
  dialog.urls = new Set();
  cloudMovePreviewObserver = null;
  cloudMovePreviewGrid.replaceChildren();
  cloudMovePreviewGrid.classList.toggle('single', dialog.paths.length === 1);
  const files = new Map(state.categories.flatMap(cat => cat.files.map(file => [file.path, file])));
  for (const path of dialog.paths) {
    const file = files.get(path);
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('aria-label', '放大查看待迁移图片');
    button.title = '点击放大图片';
    const img = document.createElement('img');
    img.alt = '待迁移图片';
    img.loading = 'lazy';
    img.decoding = 'async';
    const status = document.createElement('span');
    status.className = 'thumb-loading';
    status.textContent = '加载中…';
    button.append(img, status);
    button.disabled = true;
    const load = async () => {
      if (!file || cloudMoveDialog !== dialog) return;
      const direct = rawImageUrl(file);
      const fallback = async () => {
        try {
          const bytes = await imagePool(() => getFileContent(file.path));
          const blobUrl = URL.createObjectURL(new Blob([bytes], { type: imageMime(file.path) }));
          if (cloudMoveDialog !== dialog || !button.isConnected) {
            URL.revokeObjectURL(blobUrl);
            return;
          }
          dialog.urls.add(blobUrl);
          img.src = blobUrl;
        } catch {
          if (cloudMoveDialog !== dialog) return;
          status.textContent = '加载失败，点击重试';
          button.disabled = false;
          button.dataset.failed = 'yes';
        }
      };
      img.onload = () => {
        if (cloudMoveDialog !== dialog) return;
        status.classList.add('is-hidden');
        button.disabled = false;
        delete button.dataset.failed;
      };
      img.onerror = () => { img.onerror = null; void fallback(); };
      if (direct) img.src = direct;
      else await fallback();
    };
    button.addEventListener('click', () => {
      if (button.dataset.failed) {
        button.disabled = true;
        button.dataset.failed = '';
        status.textContent = '加载中…';
        void load();
        return;
      }
      if (!img.src) return;
      cloudMoveZoomFocus = button;
      mimg.src = img.src;
      mask.classList.add('cloud-move-zoom', 'show');
    });
    button.dataset.loadState = 'waiting';
    button._startCloudPreview = () => {
      if (button.dataset.loadState !== 'waiting') return;
      button.dataset.loadState = 'started';
      void load();
    };
    cloudMovePreviewGrid.appendChild(button);
  }
  if (typeof window.IntersectionObserver === 'function') {
    cloudMovePreviewObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        cloudMovePreviewObserver?.unobserve(entry.target);
        entry.target._startCloudPreview?.();
      }
    }, { root: cloudMovePreviewGrid, rootMargin: '100px' });
    for (const button of cloudMovePreviewGrid.querySelectorAll('button')) cloudMovePreviewObserver.observe(button);
  } else {
    for (const button of cloudMovePreviewGrid.querySelectorAll('button')) button._startCloudPreview();
  }
}
function openCloudMoveDialog(paths) {
  if (!cloudMoveAllowed() || cloudMoveBusy || !state.currentCat || !paths.length) return;
  cloudMoveDialog = {
    source: state.currentCat,
    paths: [...paths],
    configKey: [config.platform, config.owner, config.repo, config.branch, config.token].join('\0'),
    plan: null,
  };
  cloudMoveDescription.textContent = '从「' + state.currentCat + '」移动 ' + paths.length + ' 张图片，请核对缩略图。';
  cloudMoveReview.classList.add('is-hidden');
  cloudMoveReview.textContent = '';
  cloudMoveNew.value = '';
  cloudMoveContinue.textContent = '预览迁移';
  cloudMoveTargets();
  cloudMoveMask.classList.remove('is-hidden');
  cloudMovePictures(cloudMoveDialog);
  cloudMoveSetBusy(false);
  cloudMoveTarget.focus();
}
function closeCloudMoveDialog() {
  if (cloudMoveBusy) return;
  const old = cloudMoveDialog;
  cloudMoveDialog = null;
  for (const url of old?.urls || []) URL.revokeObjectURL(url);
  cloudMovePreviewObserver?.disconnect();
  cloudMovePreviewObserver = null;
  cloudMovePreviewGrid.replaceChildren();
  cloudMoveMask.classList.add('is-hidden');
  cloudMoveReview.classList.add('is-hidden');
}
cloudMoveModeBtn.addEventListener('click', () => {
  if (cloudMoveBusy || !cloudMoveAllowed()) return;
  cloudMoveMode = !cloudMoveMode;
  cloudMoveSelected.clear();
  cloudMoveRefreshUI();
});
cloudMovePage.addEventListener('click', () => {
  if (cloudMoveBusy) return;
  const cards = gridEl.querySelectorAll('.grid-item[data-path]');
  let skipped = 0;
  for (const card of cards) {
    if (cloudMoveSelected.has(card.dataset.path)) continue;
    if (cloudMoveSelected.size === 50) { skipped++; continue; }
    cloudMoveSelected.add(card.dataset.path);
  }
  cloudMoveRefreshUI();
  if (skipped) toast('每次最多移动 50 张，请分批操作', false);
});
cloudMoveClear.addEventListener('click', () => { cloudMoveSelected.clear(); cloudMoveRefreshUI(); });
cloudMoveOpen.addEventListener('click', () => openCloudMoveDialog([...cloudMoveSelected]));
cloudMoveCancel.addEventListener('click', closeCloudMoveDialog);
cloudMoveMask.addEventListener('click', event => {
  if (event.target === cloudMoveMask) closeCloudMoveDialog();
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && cloudMoveDialog && !mask.classList.contains('show')) {
    event.preventDefault();
    closeCloudMoveDialog();
  }
});
cloudMoveContinue.addEventListener('click', async () => {
  const dialog = cloudMoveDialog;
  if (!dialog || cloudMoveBusy || !cloudMoveAllowed()) return;
  if (dialog.configKey !== [config.platform, config.owner, config.repo, config.branch, config.token].join('\0')) {
    toast('仓库连接已变化，请重新打开迁移窗口', false);
    closeCloudMoveDialog();
    return;
  }
  if (!dialog.plan) {
    const target = cloudMoveNew.value.trim() || cloudMoveTarget.value;
    if (!target || target === dialog.source) {
      toast('请选择与原分类不同的目标分类', false);
      return;
    }
    cloudMoveSetBusy(true);
    try {
      const plan = await previewCloudMove({
        owner: config.owner, repo: config.repo, branch: config.branch || 'main',
        source: dialog.source, target, paths: dialog.paths,
        request: (method, path, options) => ghRequest(method, path, options),
      });
      if (dialog !== cloudMoveDialog) return;
      dialog.plan = plan;
      cloudMoveReview.textContent = '即将从「' + dialog.source + '」移动 ' + plan.items.length
        + ' 张到「' + target + '」。\nGitHub 将一次性更新图片路径与感知索引。\n预览 5 分钟内有效，请确认后提交。';
      cloudMoveReview.classList.remove('is-hidden');
      cloudMoveContinue.textContent = '确认移动 ' + plan.items.length + ' 张';
    } catch (error) {
      toast('迁移预览失败：' + error.message, false);
    } finally { cloudMoveSetBusy(false); }
    return;
  }
  cloudMoveSetBusy(true);
  const plan = dialog.plan;
  dialog.plan = null; // Consume locally before any GitHub writes; avoid double-submit.
  try {
    const result = await confirmCloudMove({
      plan,
      request: (method, path, options) => ghRequest(method, path, options),
    });
    closeCloudMoveDialogForced();
    cloudMoveReset();
    clearImageCache();
    const synced = await syncFromRemote({ force: true });
    if (!synced) toast('远端移动已完成，但刷新失败；请手动同步核对', false);
    else toast('已安全移动 ' + result.moved + ' 张图片');
  } catch (error) {
    cloudMoveReview.classList.add('is-hidden');
    cloudMoveContinue.textContent = '重新预览迁移';
    toast('迁移未确认：' + error.message, false);
  } finally {
    cloudMoveSetBusy(false);
  }
});
function closeCloudMoveDialogForced() {
  cloudMoveBusy = false;
  closeCloudMoveDialog();
}

function closeCloudDeleteCategory() {
  cloudCategoryDeleteMaskHide();
  cloudCategoryDeletePlan = null;
  cloudDeleteCategoryName.value = '';
  cloudDeleteCategoryConfirm.disabled = true;
}
function cloudCategoryDeleteMaskHide() {
  cloudDeleteCategoryMask.classList.add('is-hidden');
}
cloudDeleteCategoryCancel.addEventListener('click', closeCloudDeleteCategory);
cloudDeleteCategoryName.addEventListener('input', () => {
  cloudDeleteCategoryConfirm.disabled = cloudCategoryDeleteBusy || !cloudCategoryDeletePlan
    || cloudDeleteCategoryName.value !== cloudCategoryDeletePlan.category;
});
cloudDeleteCategoryBtn.addEventListener('click', async () => {
  const category = state.currentCat;
  if (!canWrite() || config.platform !== 'github' || cloudCategoryDeleteBusy
    || !state.categories.some(cat => cat.name === category)) return;
  cloudCategoryDeleteBusy = true;
  renderTabs();
  try {
    const plan = await previewCloudCategoryDelete({
      owner: config.owner, repo: config.repo, branch: config.branch || 'main',
      category, request: (method, path, options) => ghRequest(method, path, options),
    });
    cloudCategoryDeletePlan = {
      ...plan,
      configKey: [config.platform, config.owner, config.repo, config.branch, config.token].join('\0'),
    };
    cloudDeleteCategoryName.value = '';
    cloudDeleteCategoryName.placeholder = plan.category;
    cloudDeleteCategorySummary.textContent = '分类「' + plan.category + '」包含 ' + plan.items.length
      + ' 张图片。确认后将从 GitHub 永久删除该分类及其图片。';
    cloudDeleteCategoryConfirm.disabled = true;
    cloudDeleteCategoryMask.classList.remove('is-hidden');
    cloudDeleteCategoryName.focus();
  } catch (error) {
    toast('删除分类预览失败：' + error.message, false);
  } finally {
    cloudCategoryDeleteBusy = false;
    renderTabs();
  }
});
cloudDeleteCategoryConfirm.addEventListener('click', async () => {
  const plan = cloudCategoryDeletePlan;
  if (!plan || cloudCategoryDeleteBusy || cloudDeleteCategoryName.value !== plan.category) return;
  if (plan.configKey !== [config.platform, config.owner, config.repo, config.branch, config.token].join('\0')) {
    closeCloudDeleteCategory();
    toast('仓库设置已改变，请重新预览删除', false);
    return;
  }
  cloudCategoryDeleteBusy = true;
  cloudDeleteCategoryConfirm.disabled = true;
  cloudDeleteCategoryCancel.disabled = true;
  cloudCategoryDeletePlan = null; // single-use browser confirmation
  try {
    const result = await confirmCloudCategoryDelete({
      plan, typedCategory: cloudDeleteCategoryName.value,
      request: (method, path, options) => ghRequest(method, path, options),
    });
    cloudCategoryDeleteMaskHide();
    cloudMoveReset();
    for (const path of result.paths) state.pendingDeletedPaths.add(path);
    state.categories = state.categories.filter(cat => cat.name !== plan.category);
    state.currentCat = ALL_CATEGORY;
    state.currentPage = 1;
    clearImageCache();
    const synced = await syncFromRemote({ force: true });
    if (!synced) toast('分类远端删除成功，但页面刷新失败，请手动同步核对', false);
    else toast('已删除分类「' + plan.category + '」及 ' + result.deleted + ' 张图片');
  } catch (error) {
    cloudCategoryDeleteMaskHide();
    toast('删除分类未确认：' + error.message, false);
  } finally {
    cloudCategoryDeleteBusy = false;
    cloudDeleteCategoryCancel.disabled = false;
    renderTabs();
  }
});

// ──────────────────────────────────────────────
// UI: Status & connection
// ──────────────────────────────────────────────
function updateStatus(connected, extra = '') {
  state.connected = connected;
  statusBar.className = 'status-bar ' + (connected ? 'connected' : 'disconnected');
  statusText.textContent = connected ? `已连接 ${config.platform}/${config.owner}/${config.repo}` : '未连接';
  statusStats.textContent = connected && !canWrite() ? `${extra} · 只读模式` : extra;
}

function showMainUI(show) {
  welcomeCard.classList.toggle('is-hidden', show);
  uploadCard.classList.toggle('is-hidden', !(show && canWrite()));
  browseCard.classList.toggle('is-hidden', !show);
  if (!canWrite()) document.querySelectorAll('.del-btn').forEach(button => button.remove());
  cloudMoveRefreshUI();
}

// ──────────────────────────────────────────────
// Sync: fetch tree & render
// ──────────────────────────────────────────────
async function syncFromRemote({ force = false } = {}) {
  if (!hasReadConfig()) return false;
  if (config.platform !== 'github' && !config.token) return false;

  const syncConfig = { ...config };
  const syncConfigKey = [
    syncConfig.platform,
    syncConfig.owner,
    syncConfig.repo,
    syncConfig.branch || 'main',
    syncConfig.token || '',
  ].join('\u0000');
  if (!force && state.syncPromise && state.syncConfigKey === syncConfigKey) {
    return state.syncPromise;
  }

  state.syncAbortController?.abort();
  const controller = new AbortController();
  const syncGeneration = ++state.syncGeneration;
  syncBtn.classList.add('spinning');

  const syncPromise = (async () => {
    try {
      const tree = await getTree(syncConfig, { signal: controller.signal });
      if (syncGeneration !== state.syncGeneration || controller.signal.aborted) return false;
      state.treeFetched = true;

      const remotePaths = new Set(tree.map(entry => entry.path));
      for (const path of [...state.pendingDeletedPaths]) {
        if (!remotePaths.has(path)) state.pendingDeletedPaths.delete(path);
      }
      const visibleTree = tree.filter(entry => !state.pendingDeletedPaths.has(entry.path));

      state.shaCache = Object.fromEntries(visibleTree.map(entry => [entry.path, entry.sha]));
      state.categories = parseCategories(visibleTree);
      const totalImages = state.categories.reduce((s, c) => s + c.files.length, 0);
      updateStatus(true, `${state.categories.length} 分类 / ${totalImages} 张`);
      renderTabs();
      renderOptions();
      showMainUI(true);
      if (state.categories.length && (!state.currentCat ||
          (state.currentCat !== ALL_CATEGORY && !state.categories.some(cat => cat.name === state.currentCat)))) {
        state.currentCat = state.categories[0].name;
        state.currentPage = 1;
        renderTabs();
      }
      if (state.currentCat) await loadCategoryImages();
      cloudMoveRefreshUI();
      return syncGeneration === state.syncGeneration && !controller.signal.aborted;
    } catch (e) {
      if (e?.name === 'AbortError' || syncGeneration !== state.syncGeneration) return false;
      updateStatus(false);
      toast(e.message, false);
      if (!state.treeFetched) showMainUI(false);
      return false;
    }
  })();

  state.syncAbortController = controller;
  state.syncConfigKey = syncConfigKey;
  state.syncPromise = syncPromise;
  try {
    return await syncPromise;
  } finally {
    if (state.syncPromise === syncPromise) {
      state.syncPromise = null;
      state.syncAbortController = null;
      state.syncConfigKey = '';
      syncBtn.classList.remove('spinning');
    }
  }
}

// ──────────────────────────────────────────────
// UI: Tabs
// ──────────────────────────────────────────────
function renderTabs() {
  const deletable = canWrite() && config.platform === 'github'
    && !cloudCategoryDeleteBusy && !cloudMoveBusy && !cloudMoveMode
    && state.categories.some(cat => cat.name === state.currentCat);
  cloudDeleteCategoryBtn.classList.toggle('is-hidden', !deletable);
  cloudDeleteCategoryBtn.disabled = !deletable;
  tabsEl.replaceChildren();
  if (!state.categories.length) {
    const empty = document.createElement('span');
    empty.className = 'tabs-empty';
    empty.textContent = '暂无分类，上传图片时会自动创建';
    tabsEl.appendChild(empty);
    return;
  }

  const totalImages = state.categories.reduce((sum, cat) => sum + cat.files.length, 0);
  const options = [
    { name: '全部', key: ALL_CATEGORY, count: totalImages },
    ...state.categories.map(cat => ({ name: cat.name, key: cat.name, count: cat.files.length })),
  ];
  for (const cat of options) {
    const t = document.createElement('button');
    t.type = 'button';
    t.className = 'tab' + (cat.key === state.currentCat ? ' active' : '');
    t.setAttribute('aria-pressed', String(cat.key === state.currentCat));
    const catName = document.createElement('span');
    catName.textContent = cat.name;
    const count = document.createElement('span');
    count.className = 'count';
    count.textContent = `(${cat.count})`;
    t.append(catName, count);
    t.onclick = () => {
      if (cloudMoveBusy) return;
      cloudMoveReset();
      state.currentCat = cat.key;
      state.currentPage = 1;
      renderTabs();
      void loadCategoryImages();
    };
    tabsEl.appendChild(t);
  }
}

function renderOptions() {
  const ph = upSel.querySelector("option[value='']");
  upSel.innerHTML = '';
  const def = ph || Object.assign(document.createElement('option'), { value: '', textContent: '选择分类...' });
  upSel.appendChild(def);
  for (const cat of state.categories) {
    const o = document.createElement('option');
    o.value = cat.name; o.textContent = cat.name;
    upSel.appendChild(o);
  }
}

// A successful Git DELETE should be reflected in the UI immediately.
// Keep a tombstone until a later tree fetch confirms the path is actually gone,
// so a briefly stale branch tree cannot make the deleted image reappear.
async function hideDeletedPathImmediately(path) {
  const cachedUrl = state.imageCache[path];
  if (cachedUrl) {
    try { URL.revokeObjectURL(cachedUrl); } catch {}
    delete state.imageCache[path];
  }
  delete state.shaCache[path];

  state.categories = state.categories
    .map(cat => ({ ...cat, files: cat.files.filter(file => file.path !== path) }))
    .filter(cat => cat.files.length > 0);

  if (state.currentCat !== ALL_CATEGORY && !state.categories.some(cat => cat.name === state.currentCat)) {
    state.currentCat = state.categories[0]?.name || '';
    state.currentPage = 1;
  }

  const current = state.categories.find(cat => cat.name === state.currentCat);
  const visibleCount = state.currentCat === ALL_CATEGORY
    ? state.categories.reduce((sum, cat) => sum + cat.files.length, 0)
    : (current?.files.length || 0);
  const maxPage = Math.max(1, Math.ceil(visibleCount / state.perPage));
  state.currentPage = Math.min(state.currentPage, maxPage);

  const totalImages = state.categories.reduce((sum, cat) => sum + cat.files.length, 0);
  updateStatus(true, `${state.categories.length} 分类 / ${totalImages} 张`);
  renderTabs();
  renderOptions();
  await loadCategoryImages();
}

// ──────────────────────────────────────────────
// UI: Grid (load images for current page)
// ──────────────────────────────────────────────
async function loadCategoryImages() {
  const renderToken = ++state.imageRenderToken;
  const allMode = state.currentCat === ALL_CATEGORY;
  const cat = allMode
    ? { files: state.categories.flatMap(c => c.files) }
    : state.categories.find(c => c.name === state.currentCat);
  if (!cat) {
    pruneImageCache(new Set());
    gridEl.innerHTML = '<div class="empty"><div class="icon">📂</div>选择一个分类查看图片</div>';
    return;
  }

  const sortedFiles = sortBrowseFiles(cat.files, state.sortMode);
  const total = sortedFiles.length;
  state.totalPages = Math.max(1, Math.ceil(total / state.perPage));
  if (state.currentPage > state.totalPages) state.currentPage = state.totalPages;

  const start = (state.currentPage - 1) * state.perPage;
  const pageFiles = sortedFiles.slice(start, start + state.perPage);
  pruneImageCache(new Set(pageFiles.map(file => file.path)));

  if (!pageFiles.length) {
    gridEl.innerHTML = '<div class="empty"><div class="icon">🍃</div>当前范围暂无图片</div>';
    renderPagination();
    return;
  }

  gridEl.innerHTML = '';
  for (const file of pageFiles) {
    const div = document.createElement('div');
    div.className = 'grid-item';
    const fileName = file.path.split('/').pop();
    const idx = fileName.match(/^(\d+)/);
    const categoryName = file.path.split('/')[1] || '';
    const categoryBadge = document.createElement('span');
    categoryBadge.className = 'category-chip';
    categoryBadge.textContent = categoryName;
    categoryBadge.title = `分类：${categoryName}`;

    // Placeholder
    const placeholder = document.createElement('div');
    placeholder.className = 'grid-placeholder';
    placeholder.textContent = '⏳';
    div.appendChild(placeholder);

    const badge = document.createElement('span');
    badge.className = 'badge';
    badge.textContent = '#' + (idx ? idx[1] : '?');

    const del = document.createElement('button');
    del.className = 'del-btn';
    del.textContent = '×';
    del.onclick = async (e) => {
      e.stopPropagation();
      const yes = await confirm2(`确认删除 ${fileName}？`);
      if (!yes) return;
      try {
        await deleteFile(file.path, `Delete ${fileName}`);
        state.pendingDeletedPaths.add(file.path);
        await hideDeletedPathImmediately(file.path);
        if (state.galleryIndex && Object.prototype.hasOwnProperty.call(state.galleryIndex, file.path)) {
          delete state.galleryIndex[file.path];
          await saveGalleryIndex(state.galleryIndex);
        }
        toast(`已删除 ${fileName}`);
        await syncFromRemote({ force: true });
      } catch (err) { toast('删除失败: ' + err.message, false); }
    };

    div.appendChild(badge);
    if (allMode) div.appendChild(categoryBadge);
    if (canWrite()) div.appendChild(del);

    const directUrl = config.platform === 'github' ? rawImageUrl(file) : '';
    if (directUrl) {
      div.innerHTML = '';
      const img = document.createElement('img');
      img.src = directUrl;
      img.loading = 'lazy';
      img.decoding = 'async';
      img.alt = fileName;
      img.onerror = () => {
        img.onerror = null;
        imagePool(() => withRetry(async () => {
          if (renderToken !== state.imageRenderToken) return;
          const blobUrl = await getImageObjectUrl(file);
          if (!blobUrl || renderToken !== state.imageRenderToken) return;
          img.src = blobUrl;
        })).catch((err) => {
          if (renderToken !== state.imageRenderToken) return;
          console.warn(`[Gallery] raw/CDN fallback failed: ${fileName}`, err?.message);
          div.replaceChildren();
          const errorBox = document.createElement('div');
          errorBox.className = 'grid-error';
          const errorTitle = document.createElement('span');
          errorTitle.textContent = '加载失败';
          const errorHint = document.createElement('span');
          errorHint.className = 'grid-error-hint';
          errorHint.textContent = '点击重试';
          errorBox.append(errorTitle, errorHint);
          div.append(errorBox, badge);
          if (allMode) div.appendChild(categoryBadge);
          if (canWrite()) div.appendChild(del);
          addCloudMoveControls(div, file);
        });
      };
      div.appendChild(img);
      div.appendChild(badge);
      if (allMode) div.appendChild(categoryBadge);
      if (canWrite()) div.appendChild(del);
    } else {
      // Load image via Contents API with concurrency pool & retry
      imagePool(() => withRetry(async () => {
      if (renderToken !== state.imageRenderToken) return;
      const blobUrl = await getImageObjectUrl(file);
      if (!blobUrl || renderToken !== state.imageRenderToken) return;
      div.innerHTML = '';
      const img = document.createElement('img');
      img.src = blobUrl; img.loading = 'lazy';
      div.appendChild(img);
      div.appendChild(badge);
      if (allMode) div.appendChild(categoryBadge);
      if (canWrite()) div.appendChild(del);
      addCloudMoveControls(div, file);
      })).catch((err) => {
      if (renderToken !== state.imageRenderToken) return;
      console.warn(`[Gallery] 加载失败: ${fileName}`, err?.message);
      div.replaceChildren();
      const errorBox = document.createElement('div');
      errorBox.className = 'grid-error';
      const errorTitle = document.createElement('span');
      errorTitle.textContent = '加载失败';
      const errorHint = document.createElement('span');
      errorHint.className = 'grid-error-hint';
      errorHint.textContent = '点击重试';
      errorBox.append(errorTitle, errorHint);
      div.append(errorBox, badge);
      if (allMode) div.appendChild(categoryBadge);
      if (canWrite()) div.appendChild(del);
      addCloudMoveControls(div, file);
      });
    }

    addCloudMoveControls(div, file);
    div.onclick = async () => {
      if (cloudMoveMode) { cloudMoveToggle(file.path); return; }
      try {
        if (config.platform === 'github') {
          const directUrl = rawImageUrl(file);
          mimg.onerror = async () => {
            mimg.onerror = null;
            try {
              const fallbackUrl = await getImageObjectUrl(file);
              if (fallbackUrl) mimg.src = fallbackUrl;
            } catch {
              toast('无法加载图片', false);
            }
          };
          mimg.src = directUrl;
          mask.classList.add('show');
          return;
        }
        mimg.onerror = null;
        const blobUrl = await getImageObjectUrl(file);
        if (!blobUrl) return;
        mimg.src = blobUrl;
        mask.classList.add('show');
      } catch { toast('无法加载图片', false); }
    };

    gridEl.appendChild(div);
  }

  renderPagination();
  cloudMoveRefreshUI();
}

// ──────────────────────────────────────────────
// UI: Pagination
// ──────────────────────────────────────────────
function renderPagination() {
  if (state.totalPages <= 1) { pagerEl.classList.add('is-hidden'); return; }
  pagerEl.classList.remove('is-hidden');
  firstBtn.disabled = state.currentPage <= 1;
  prevBtn.disabled = state.currentPage <= 1;
  nextBtn.disabled = state.currentPage >= state.totalPages;
  lastBtn.disabled = state.currentPage >= state.totalPages;
  pageIndicator.innerHTML = '<span class="cur">' + state.currentPage + '</span> / ' + state.totalPages;
}

firstBtn.onclick = () => { if (state.currentPage > 1) { state.currentPage = 1; loadCategoryImages(); } };
prevBtn.onclick = () => { if (state.currentPage > 1) { state.currentPage--; loadCategoryImages(); } };
nextBtn.onclick = () => { if (state.currentPage < state.totalPages) { state.currentPage++; loadCategoryImages(); } };
lastBtn.onclick = () => { if (state.currentPage < state.totalPages) { state.currentPage = state.totalPages; loadCategoryImages(); } };
browseSort.onchange = () => {
  state.sortMode = browseSort.value;
  state.currentPage = 1;
  void loadCategoryImages();
};
perPageInput.onchange = () => {
  let v = parseInt(perPageInput.value);
  if (isNaN(v) || v < 1) v = 21;
  v = Math.max(1, Math.min(200, v));
  perPageInput.value = v;
  if (v !== state.perPage) {
    state.perPage = v; state.currentPage = 1;
    clearImageCache();
    loadCategoryImages();
  }
};
perPageInput.onkeydown = e => { if (e.key === 'Enter') perPageInput.onchange(); };

// ──────────────────────────────────────────────
// Upload
// ──────────────────────────────────────────────
async function rollbackUploadedResults(uploadedResults, galleryIndex) {
  const rollbackFailures = [];
  for (const result of [...uploadedResults].reverse()) {
    try {
      await deleteFile(result.gitPath, `Rollback ${result.fileName}: gallery index update failed`);
      delete galleryIndex[result.gitPath];
    } catch (error) {
      rollbackFailures.push({ path: result.gitPath, error });
      console.error(`[Gallery] 补偿删除失败: ${result.gitPath}`, error);
    }
  }
  return rollbackFailures;
}

dropZone.onclick = () => fileInput.click();
dropZone.ondragover = e => { e.preventDefault(); dropZone.classList.add('dragover'); };
dropZone.ondragleave = () => dropZone.classList.remove('dragover');
dropZone.ondrop = async e => {
  e.preventDefault();
  dropZone.classList.remove('dragover');
  const files = Array.from(e.dataTransfer.files);
  await addFiles(files);
};
fileInput.onchange = async () => {
  const files = Array.from(fileInput.files);
  fileInput.value = '';
  await addFiles(files);
};

function digestToHex(digest) {
  return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join('');
}

async function hashFile(file) {
  const header = new TextEncoder().encode(`blob ${file.size}\0`);
  const blobDigest = await crypto.subtle.digest(
    'SHA-1',
    await new Blob([header, file]).arrayBuffer(),
  );
  const blobSha = digestToHex(blobDigest);
  return {
    signature: blobSha,
    blobSha,
  };
}

async function addFiles(fl) {
  let skipped = 0;
  for (const f of fl) {
    if (!f.type.startsWith('image/')) continue;
    if (config.platform === 'github' && f.size > GITHUB_MAX_BLOB_BYTES) {
      skipped++;
      toast(`${f.name || '图片'} 超过 GitHub 单文件 100 MiB 限制`, false);
      continue;
    }
    const { signature, blobSha } = await hashFile(f);
    const perceptualHashValue = await perceptualHash(f);
    if (state.pendingFiles.some(s => s.signature === signature)) {
      skipped++;
      continue;
    }
    state.pendingFiles.push({ file: f, signature, blobSha, perceptualHash: perceptualHashValue });
  }
  if (skipped > 0) toast(`已跳过待上传队列中的 ${skipped} 张完全重复图片`);
  renderPreview();
}

function renderPreview() {
  reconcilePreviewObjectUrls();
  previewEl.innerHTML = '';
  if (!state.pendingFiles.length) {
    previewEl.classList.add('is-hidden'); upActions.classList.add('is-hidden'); return;
  }
  previewEl.classList.remove('is-hidden');
  upActions.classList.remove('is-hidden');
  upCount.textContent = state.pendingFiles.length;
  state.pendingFiles.forEach((item, i) => {
    const d = document.createElement('div');
    d.className = 'preview-item';
    const img = document.createElement('img');
    img.src = state.previewObjectUrls[item.signature];
    img.alt = item.file.name || '待上传图片';
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'rm';
    removeBtn.textContent = '×';
    removeBtn.onclick = () => { state.pendingFiles.splice(i, 1); renderPreview(); };
    d.append(img, removeBtn);
    previewEl.appendChild(d);
  });
}

function fileToBase64(file) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(r.result.split(',')[1]);
    r.onerror = rej;
    r.readAsDataURL(file);
  });
}

function formatMiB(bytes) {
  return `${(Number(bytes || 0) / (1024 * 1024)).toFixed(1)} MiB`;
}

function largeGitHubBlobProxyPath(cfg) {
  return `/__gallery-github-blob/${encodeURIComponent(cfg.owner)}/${encodeURIComponent(cfg.repo)}`;
}

function largeBlobRetryable(error) {
  const status = Number(error?.status || 0);
  return error?.retryable === true
    || !status
    || status === 429
    || [500, 502, 503, 504].includes(status);
}

function supportsStreamingRequestUploads() {
  try {
    let duplexAccessed = false;
    const request = new Request(location.origin, {
      method: 'POST',
      body: new ReadableStream(),
      get duplex() {
        duplexAccessed = true;
        return 'half';
      },
    });
    return duplexAccessed && !request.headers.has('Content-Type');
  } catch {
    return false;
  }
}

async function uploadLargeGitHubBlob(file, gitPath, cfg) {
  if (!cfg.token) throw new Error('大图片上传需要有效 GitHub Token');
  if (file.size > CLOUD_PROXY_MAX_RAW_BYTES) {
    throw new Error(`Cloud 稳定上传通道暂支持不超过 ${formatMiB(CLOUD_PROXY_MAX_RAW_BYTES)} 的单图`);
  }
  const canStreamRequest = supportsStreamingRequestUploads();
  let compatibilityBase64 = null;
  let lastError = null;
  for (let attempt = 0; attempt < 3; attempt++) {
    progressText.textContent = `正在${canStreamRequest ? '流式' : '兼容模式'}上传大图片 ${
      file.name || gitPath
    }（${formatMiB(file.size)}）${attempt ? `，重试 ${attempt + 1}/3` : ''}...`;
    try {
      const body = canStreamRequest
        ? createBase64UploadStream(file.stream())
        : (compatibilityBase64 ??= await fileToBase64(file));
      const resp = await fetch(largeGitHubBlobProxyPath(cfg), {
        method: 'POST',
        headers: {
          Authorization: `token ${cfg.token}`,
          'Content-Type': 'text/plain',
          'X-Gallery-Blob-Size': String(file.size),
          'X-Gallery-Content-Encoding': 'base64',
        },
        body,
        ...(canStreamRequest ? { duplex: 'half' } : {}),
      });
      let data = null;
      try { data = await resp.json(); } catch { data = null; }
      if (!resp.ok) {
        const err = new Error(data?.message || `大图片代理上传失败：HTTP ${resp.status}`);
        err.status = resp.status;
        const rateLimited = resp.status === 429
          || resp.headers.get('x-ratelimit-remaining') === '0'
          || /rate limit/i.test(data?.message || '');
        if (rateLimited || [500, 502, 503, 504].includes(resp.status)) err.retryable = true;
        const retryAfterSeconds = Number(resp.headers.get('retry-after') || 0);
        if (retryAfterSeconds > 0) {
          err.retryAfterMs = Math.min(10_000, Math.max(250, retryAfterSeconds * 1000));
        }
        throw err;
      }
      const sha = data?.sha;
      if (!sha) throw new Error('GitHub 大图片 Blob 创建成功但未返回 SHA');
      return sha;
    } catch (error) {
      lastError = error;
      if (!largeBlobRetryable(error) || attempt === 2) throw error;
      const delay = error?.retryAfterMs ?? (500 * (2 ** attempt));
      await new Promise(resolve => setTimeout(resolve, Math.min(10_000, delay)));
    }
  }
  throw lastError || new Error('大图片代理上传失败');
}

function categoryBlobShas(category) {
  const found = state.categories.find(item => item.name === category);
  return new Set((found?.files || []).map(file => file.sha).filter(Boolean));
}

async function uploadFileWithRetry(cat, file, ext, contentB64, blobSha, startIdx) {
  let index = startIdx;
  for (let attempt = 0; attempt < 3; attempt++) {
    if (categoryBlobShas(cat).has(blobSha)) {
      return { duplicate: true };
    }
    const fileName = `${index}${ext}`;
    const gitPath = `gallery/${cat}/${fileName}`;
    try {
      await putFile(gitPath, contentB64, `Upload ${cat}/${fileName}`);
      return { duplicate: false, index, fileName, gitPath };
    } catch (e) {
      const canRetry = (e.status === 409 || e.status === 422) && attempt < 2;
      if (!canRetry) throw e;
      await syncFromRemote({ force: true });
      if (categoryBlobShas(cat).has(blobSha)) {
        return { duplicate: true };
      }
      index = getNextIndex();
    }
  }
  throw new Error('上传冲突重试失败');
}

upBtn.onclick = async () => {
  const cat = upInput.value.trim() || upSel.value;
  if (!cat) { toast('请选择或输入分类', false); return; }
  if (!state.pendingFiles.length) { toast('请选择图片', false); return; }

  upBtn.disabled = true;
  progressWrap.classList.add('show');
  progressText.textContent = '正在同步并检查重复图片...';
  progressBar.value = 0;

  const uploadedResults = [];
  try {
    let tree = await getTree();
    state.shaCache = Object.fromEntries(tree.map(entry => [entry.path, entry.sha]));
    state.categories = parseCategories(tree);
    const galleryIndex = await ensureGalleryIndex(tree, cat);

    const uploadQueue = [];
    const rejectedItems = [];
    let exactDuplicate = 0;
    let similarSkipped = 0;

    for (const item of state.pendingFiles) {
      const exact = exactRemoteMatch(tree, item.blobSha, cat);
      if (exact) {
        exactDuplicate++;
        rejectedItems.push(item);
        const number = getImageIndex(exact.path);
        const exactMatch = { ...exact, number: exact.number || number, similarity: 1 };
        const comparisonRows = await buildConfirmComparisonRows([exactMatch], item);
        await confirm2(
          `发现完全重复图片：#${number || '?'}（${exact.path}）。这张图不会重复上传。`,
          { comparisonRows, yesText: '知道了', hideNo: true }
        );
        continue;
      }

      const similar = similarRemoteMatches(galleryIndex, item.perceptualHash, cat);
      if (similar.length) {
        const labels = similar.map(match => `#${match.number || '?'} ${(match.similarity * 100).toFixed(1)}%`).join('、');
        const comparisonRows = await buildConfirmComparisonRows(similar, item);
        const force = await confirm2(
          `发现相似图片：${labels}。请横向对比后确认是否仍然上传。`,
          { comparisonRows, yesText: '仍然上传', noText: '跳过' }
        );
        if (!force) {
          similarSkipped++;
          rejectedItems.push(item);
          continue;
        }
      }
      uploadQueue.push(item);
    }

    let nextIdx = getNextIndex();
    let uploaded = 0;
    const failedItems = [];
    const plannedUploads = uploadQueue.map(item => {
      const index = nextIdx++;
      const fileName = `${index}${getExt(item.file.name)}`;
      return { item, index, fileName, gitPath: `gallery/${cat}/${fileName}` };
    });

    if (config.platform === 'github' && plannedUploads.length) {
      const nextGalleryIndex = { ...galleryIndex };
      for (const result of plannedUploads) {
        nextGalleryIndex[result.gitPath] = result.item.perceptualHash;
      }
      const uploadConfig = { ...config };
      const blobConcurrency = plannedUploads.some(
        result => result.item.file.size >= CLOUD_PROXY_BLOB_THRESHOLD_BYTES,
      ) ? 1 : 2;
      progressText.textContent = `正在建立 ${plannedUploads.length} 张图片的原子提交...`;
      const transaction = await commitGitHubUploadTransaction({
        owner: uploadConfig.owner,
        repo: uploadConfig.repo,
        branch: uploadConfig.branch || 'main',
        request: (method, path, options = {}) => ghRequest(
          method, path, { ...options, cfg: uploadConfig },
        ),
        concurrency: blobConcurrency,
        items: plannedUploads.map(result => {
          const useBinaryProxy = result.item.file.size >= CLOUD_PROXY_BLOB_THRESHOLD_BYTES
            && result.item.file.size <= CLOUD_PROXY_MAX_RAW_BYTES;
          return {
            path: result.gitPath,
            size: result.item.file.size,
            expectedBlobSha: result.item.blobSha,
            loadContentBase64: () => fileToBase64(result.item.file),
            createBlob: useBinaryProxy ? async () => {
              const sha = await uploadLargeGitHubBlob(result.item.file, result.gitPath, uploadConfig);
              if (result.item.blobSha && sha !== result.item.blobSha) {
                throw new Error(`大图片上传完整性校验失败：${result.gitPath}`);
              }
              return sha;
            } : null,
          };
        }),
        manifest: {
          path: GALLERY_INDEX_PATH,
          contentBase64: galleryIndexBase64(nextGalleryIndex),
        },
        onProgress: (completed, total) => {
          progressText.textContent = completed === total
            ? '远端对象准备完成，正在提交图库事务...'
            : `远端对象已完成 ${completed} / ${total}，正在继续准备...`;
          progressBar.value = (completed / total) * 90;
        },
      });
      uploaded = plannedUploads.length;
      uploadedResults.push(...plannedUploads);
      Object.assign(galleryIndex, nextGalleryIndex);
      state.galleryIndex = { ...nextGalleryIndex };
      for (const entry of transaction.entries) state.shaCache[entry.path] = entry.sha;
    } else if (config.platform === 'gitee') {
      let giteeNextIndex = getNextIndex();
      for (let i = 0; i < plannedUploads.length; i++) {
        const plan = plannedUploads[i];
        const { item } = plan;
        progressText.textContent = `上传中 ${i + 1} / ${plannedUploads.length}...`;
        progressBar.value = plannedUploads.length ? (i / plannedUploads.length) * 100 : 100;
        try {
          const b64 = await fileToBase64(item.file);
          const result = await uploadFileWithRetry(
            cat, item.file, getExt(item.file.name), b64, item.blobSha, giteeNextIndex,
          );
          if (result.duplicate) {
            exactDuplicate++;
            rejectedItems.push(item);
            continue;
          }
          uploaded++;
          giteeNextIndex = result.index + 1;
          galleryIndex[result.gitPath] = item.perceptualHash;
          uploadedResults.push({ ...result, item });
          tree.push({ path: result.gitPath, sha: item.blobSha, size: item.file.size });
        } catch (e) {
          console.error(`Upload failed: ${item.file.name}`, e);
          failedItems.push(item);
        }
      }
    }

    if (config.platform === 'gitee' && uploadedResults.length) {
      try {
        await saveGalleryIndex(galleryIndex);
      } catch (indexError) {
        // Perceptual state is part of the upload transaction. Compensate every new image,
        // but never claim a full rollback when any remote delete could not be confirmed.
        const rollbackFailures = await rollbackUploadedResults(uploadedResults, galleryIndex);
        if (rollbackFailures.length) {
          const failedPaths = rollbackFailures.map(item => item.path).join('、');
          throw new Error(
            `感知查重索引更新失败；部分远端图片补偿删除失败（${failedPaths}），请立即同步核对：${indexError.message}`
          );
        }
        throw new Error(`感知查重索引更新失败；远端新增图片补偿删除已完成：${indexError.message}`);
      }
    }

    const failed = failedItems.length;
    progressBar.value = 100;
    progressText.textContent = `完成：成功 ${uploaded}，完全重复 ${exactDuplicate}，相似跳过 ${similarSkipped}，失败 ${failed}`;
    state.pendingFiles = [...rejectedItems, ...failedItems];
    renderPreview();

    if (uploaded > 0) {
      clearImageCache();
      await syncFromRemote({ force: true });
    }
    toast(
      `成功上传 ${uploaded} 张到【${cat}】` +
      (exactDuplicate ? `，拦截完全重复 ${exactDuplicate} 张` : '') +
      (similarSkipped ? `，跳过相似 ${similarSkipped} 张` : '') +
      (failed ? `，失败 ${failed} 张` : ''),
      failed === 0
    );
  } catch (e) {
    console.error('Upload preparation failed:', e);
    progressText.textContent = '检查或上传失败，请稍后重试';
    toast(`上传失败：${e.message}`, false);
  } finally {
    upBtn.disabled = false;
    setTimeout(() => { progressWrap.classList.remove('show'); progressBar.value = 0; }, 3000);
  }
};

function getExt(filename) {
  const dot = filename.lastIndexOf('.');
  if (dot < 0) return '.png';
  const ext = filename.substring(dot).toLowerCase();
  return IMAGE_SUFFIXES.has(ext) ? ext : '.png';
}

// ──────────────────────────────────────────────
// Settings
// ──────────────────────────────────────────────
function updateCredentialHint() {
  const hints = {
    memory: '仅当前页面有效，刷新或关闭页面后清除。',
    session: '刷新页面仍有效，关闭标签页后通常清除。',
    persistent: '长期保存在此浏览器，网页脚本可能读取密钥。仅在个人可信设备使用，建议使用仅授权当前图库仓库的细粒度 Token。',
  };
  cfgCredentialHint.textContent = hints[cfgCredentialMode.value] || hints.session;
}
function readConfigForm() {
  return {
    platform: cfgPlatform.value,
    owner: cfgOwner.value.trim(),
    repo: cfgRepo.value.trim(),
    branch: cfgBranch.value.trim() || 'main',
    token: cfgToken.value.trim(),
    credentialMode: cfgCredentialMode.value,
  };
}
function invalidateDifferentScopeToken() {
  if (credentialScope(readConfigForm()) !== credentialScope(config) && cfgToken.value === config.token) {
    cfgToken.value = '';
    cfgCredentialMode.value = DEFAULT_CREDENTIAL_MODE;
    updateCredentialHint();
  }
}
cfgCredentialMode.addEventListener('change', updateCredentialHint);
cfgPlatform.addEventListener('change', invalidateDifferentScopeToken);
settingsBtn.onclick = () => {
  settingsPanel.classList.toggle('show');
  if (settingsPanel.classList.contains('show')) fillConfigUI();
};

cfgDefaultGallery.onchange = () => {
  const selected = cfgDefaultGallery.selectedOptions[0];
  if (selected.value !== 'builtin') return;
  cfgPlatform.value = selected.dataset.platform;
  cfgOwner.value = selected.dataset.owner;
  cfgRepo.value = selected.dataset.repo;
  cfgBranch.value = selected.dataset.branch;
  invalidateDifferentScopeToken();
};

const markDefaultGalleryCustom = () => {
  cfgDefaultGallery.value = 'custom';
  invalidateDifferentScopeToken();
};
cfgOwner.addEventListener('input', markDefaultGalleryCustom);
cfgRepo.addEventListener('input', markDefaultGalleryCustom);
cfgBranch.addEventListener('input', markDefaultGalleryCustom);

function resetCloudConnection() {
  if (cloudMoveDialog && !cloudMoveBusy) closeCloudMoveDialog();
  state.syncAbortController?.abort();
  state.syncGeneration++;
  state.syncPromise = null;
  state.syncAbortController = null;
  state.syncConfigKey = '';
  syncBtn.classList.remove('spinning');
  cloudMoveReset();
  state.shaCache = {};
  clearImageCache();
  state.categories = [];
  state.currentCat = '';
  state.currentPage = 1;
  state.galleryIndex = null;
  state.pendingDeletedPaths.clear();
  state.treeFetched = false;
  gridEl.replaceChildren();
  renderTabs();
  renderOptions();
  updateStatus(false);
  showMainUI(false);
  if (hasReadConfig()) void syncFromRemote();
}
function settingsMutationAllowed() {
  if (cloudMoveBusy || cloudCategoryDeleteBusy || upBtn.disabled) {
    toast('请先等待当前图片操作完成', false);
    return false;
  }
  return true;
}
clearCredentialBtn.onclick = () => {
  if (!settingsMutationAllowed()) return;
  const ok = saveConfig({ ...config, token: '', credentialMode: DEFAULT_CREDENTIAL_MODE });
  fillConfigUI();
  resetCloudConnection();
  toast(ok ? '已清除此浏览器中的密钥，当前页面已退出写入模式' : '已退出写入模式，但浏览器存储清除失败，请手动清除此网站的数据', ok);
};
saveCfgBtn.onclick = () => {
  if (!settingsMutationAllowed()) return;
  const cfg = readConfigForm();
  if (!hasReadConfig(cfg)) {
    if (!cfg.owner || !cfg.repo) {
      toast('请填写仓库所有者和名称', false); return;
    }
    toast('Gitee 读取需要填写 Token', false); return;
  }
  if (cfg.platform !== 'github' && !cfg.token) {
    toast('请填写完整配置', false); return;
  }
  const ok = saveConfig(cfg);
  fillConfigUI();
  const modeText = { memory: '仅本页有效', session: '本次会话有效', persistent: '已记住密钥' };
  toast(ok ? (cfg.token ? '配置已保存：' + modeText[config.credentialMode] : '配置已保存：只读模式')
    : '浏览器存储操作失败，密钥仅在本页有效；如需清除旧密钥，请手动清除此网站的数据', ok);
  settingsPanel.classList.remove('show');
  resetCloudConnection();
};

testCfgBtn.onclick = async () => {
  const cfg = readConfigForm();
  if (!hasReadConfig(cfg)) {
    toast(cfg.owner && cfg.repo ? 'Gitee 读取需要填写 Token' : '请填写仓库所有者和名称', false); return;
  }
  testCfgBtn.disabled = true;
  testCfgBtn.textContent = '测试中...';
  try {
    const tree = await getTree(cfg);
    const imgCount = tree.filter(e => e.path.startsWith('gallery/') && IMAGE_SUFFIXES.has(e.path.substring(e.path.lastIndexOf('.')))).length;
    toast(cfg.token
      ? `认证读取成功（写权限需实际操作验证）！仓库中有 ${tree.length} 个文件，其中 ${imgCount} 张图库图片`
      : `匿名公开读取成功（只读模式）！仓库中有 ${tree.length} 个文件，其中 ${imgCount} 张图库图片`);
  } catch (e) {
    toast('连接失败: ' + e.message, false);
  } finally {
    testCfgBtn.disabled = false;
    testCfgBtn.textContent = '🔍 测试连接';
  }
};

syncBtn.onclick = async () => {
  if (!config.owner || !config.repo) { toast('请先配置仓库信息', false); settingsPanel.classList.add('show'); return; }
  if (!hasReadConfig()) { toast('请先配置可读取的仓库信息', false); settingsPanel.classList.add('show'); return; }
  clearImageCache();
  const synced = await syncFromRemote();
  if (synced && state.connected) toast('同步完成');
};

// ──────────────────────────────────────────────
// Modal
// ──────────────────────────────────────────────
function closeImageModal() {
  const fromMove = mask.classList.contains('cloud-move-zoom');
  mask.classList.remove('show', 'cloud-move-zoom');
  if (fromMove && cloudMoveZoomFocus?.isConnected) cloudMoveZoomFocus.focus();
  cloudMoveZoomFocus = null;
  mimg.removeAttribute('src');
}
closeBtn.onclick = closeImageModal;
mask.onclick = e => { if (e.target === mask) closeImageModal(); };

window.addEventListener('beforeunload', () => {
  state.syncAbortController?.abort();
  closeImageModal();
  clearImageCache();
  clearPreviewObjectUrls();
});

// ──────────────────────────────────────────────
// Theme toggle
// ──────────────────────────────────────────────
function applyTheme(theme) {
  document.documentElement.setAttribute('data-theme', theme);
  themeBtn.textContent = theme === 'dark' ? '☀️' : '🌙';
}
function getEffectiveTheme() {
  let saved = null;
  try { saved = localStorage.getItem('gallery-theme'); } catch { /* storage may be blocked */ }
  if (saved) return saved;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}
applyTheme(getEffectiveTheme());
themeBtn.onclick = () => {
  const next = getEffectiveTheme() === 'dark' ? 'light' : 'dark';
  try { localStorage.setItem('gallery-theme', next); } catch { /* current page still works */ }
  applyTheme(next);
};
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
  let saved = null;
  try { saved = localStorage.getItem('gallery-theme'); } catch { /* storage may be blocked */ }
  if (!saved) applyTheme(getEffectiveTheme());
});

// ──────────────────────────────────────────────
// Init
// ──────────────────────────────────────────────
(async function init() {
  if (config.owner && config.repo) {
    if (!hasReadConfig()) {
      showMainUI(false);
      settingsPanel.classList.add('show');
      return;
    }
    showMainUI(true);
    await syncFromRemote();
  } else {
    showMainUI(false);
    settingsPanel.classList.add('show');
  }
})();
