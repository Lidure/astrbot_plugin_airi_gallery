// A single remembered credential, bound to the exact platform/repository/branch.
// Storage suppliers are lazy: sandboxed/private browsers can throw on access.
export const CREDENTIAL_KEY = 'airi_gallery_cloud_credential_v1';
export const DEFAULT_CREDENTIAL_MODE = 'session';
export function credentialScope(cfg) {
  return JSON.stringify([cfg.platform, cfg.owner, cfg.repo, cfg.branch || 'main']);
}
export function readCredential(cfg, session, local) {
  for (const [mode, storage] of [['session', session], ['persistent', local]]) {
    try {
      const raw = storage().getItem(CREDENTIAL_KEY);
      if (!raw) continue;
      const record = JSON.parse(raw);
      if (record?.scope === credentialScope(cfg) && record.mode === mode
          && typeof record.token === 'string' && record.token.trim()) {
        return { token: record.token, credentialMode: mode };
      }
    } catch { /* Never expose storage errors or stored secret values. */ }
  }
  return { token: '', credentialMode: DEFAULT_CREDENTIAL_MODE };
}
export function writeCredential(cfg, mode, session, local) {
  // Always remove the previous record before switching modes or repositories.
  let cleared = true;
  for (const storage of [session, local]) {
    try { storage().removeItem(CREDENTIAL_KEY); }
    catch { cleared = false; }
  }
  if (!cleared) return { ok: false, credentialMode: 'memory' };
  if (!cfg.token || mode === 'memory') return { ok: true, credentialMode: mode };
  if (mode !== 'session' && mode !== 'persistent') return { ok: false, credentialMode: 'memory' };
  try {
    const storage = mode === 'session' ? session() : local();
    storage.setItem(CREDENTIAL_KEY, JSON.stringify({
      scope: credentialScope(cfg), mode, token: cfg.token,
    }));
    return { ok: true, credentialMode: mode };
  } catch {
    return { ok: false, credentialMode: 'memory' };
  }
}
