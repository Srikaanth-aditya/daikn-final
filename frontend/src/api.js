/**
 * DAIKN API client.
 *
 * Every call is same-origin ("/api/…") — the Vite dev server proxies to the
 * backend (see vite.config.js), so there is no CORS dance and no base URL
 * baked into the code. The bearer token lives in sessionStorage, exactly as
 * the previous frontend kept it.
 */

const TOKEN_KEY = 'daikn_token';

export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (token) => sessionStorage.setItem(TOKEN_KEY, token);
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY);

async function request(path, { method = 'GET', body, auth = true, raw = false, signal } = {}) {
  const headers = {};
  if (auth) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }
  if (body && !(body instanceof FormData)) headers['Content-Type'] = 'application/json';

  const res = await fetch(path, {
    method,
    headers,
    signal,
    body: body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });

  if (raw) return res;

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const error = new Error(data.detail || `Request failed (HTTP ${res.status})`);
    error.status = res.status;
    throw error;
  }
  return data;
}

export const api = {
  login: (username, password) =>
    request('/api/auth/login', { method: 'POST', auth: false, body: { username, password } }),
  me: () => request('/api/auth/me'),
  logout: () => request('/api/auth/logout', { method: 'POST' }),

  nodes: () => request('/api/nodes'),
  query: (query, { signal, sessionId } = {}) =>
    request('/api/query', { method: 'POST', body: { query, ...(sessionId ? { session_id: sessionId } : {}) }, signal }),

  ingest: (file, department) => {
    const form = new FormData();
    form.append('file', file);
    if (department) form.append('department', department);
    return request('/api/ingest', { method: 'POST', body: form });
  },

  audit: (action = '') =>
    request(`/api/audit?limit=60${action ? `&action=${encodeURIComponent(action)}` : ''}`),
  users: () => request('/api/users'),
  evaluation: () => request('/api/evaluation'),
  verifyAudit: () => request('/api/audit/verify'),
  exportAudit: (format) => request(`/api/audit/export?format=${format}`, { raw: true }),

  conflicts: (status = 'ALL', severity = '') => {
    const params = new URLSearchParams();
    if (status && status !== 'ALL') params.set('status', status);
    if (severity) params.set('severity', severity);
    const qs = params.toString();
    return request(`/api/conflicts${qs ? `?${qs}` : ''}`);
  },
  resolveConflict: (id, note) =>
    request(`/api/conflicts/${id}/resolve`, { method: 'POST', body: { note } }),
  scanConflicts: () => request('/api/conflicts/scan', { method: 'POST' }),

  storage: () => request('/api/admin/storage'),
  toggleMount: (department, enabled) =>
    request('/api/admin/storage/toggle', { method: 'POST', body: { department, enabled } }),
  probeRemote: (host, port, department) =>
    request('/api/admin/storage/probe-remote', { method: 'POST', body: { host, port, department } }),
  mountRemote: (department, host, port, authToken) =>
    request('/api/admin/storage/mount-remote', {
      method: 'POST',
      body: { department, host, port, ...(authToken ? { auth_token: authToken } : {}) },
    }),

  documentPreview: (department, sourceFile, title, snippet) => {
    const params = new URLSearchParams({ department, source_file: sourceFile || '', title: title || '', snippet: snippet || '' });
    return request(`/api/documents/preview?${params.toString()}`);
  },
};
