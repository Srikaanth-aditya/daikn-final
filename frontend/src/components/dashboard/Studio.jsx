import { useEffect, useRef, useState } from 'react';
import { Upload, X, Info } from 'lucide-react';
import { api } from '../../api';

const DEPT_META = {
  hr: { icon: 'HR', name: 'HR Node', desc: 'Leave policy, benefits, remote work, headcount' },
  finance: { icon: 'FN', name: 'Finance Node', desc: 'Fiscal records, budgets, EBITDA, allocation' },
  legal: { icon: 'LG', name: 'Legal Node', desc: 'Contracts, NDAs, litigation, compliance' },
  technical: { icon: 'TE', name: 'Technical Node', desc: 'Zero-trust infra, cloud security, APIs' },
  operations: { icon: 'OP', name: 'Operations Node', desc: 'Incidents, SLAs, disaster recovery' },
  marketing: { icon: 'MK', name: 'Marketing Node', desc: 'Campaigns, brand, leads, events' },
};

export default function Studio({ user, isAdmin, onNodesChanged }) {
  const writable = user?.writable_departments || [];
  const isViewer = writable.length === 0;
  const assigned = !isViewer && !isAdmin ? writable[0] : null;
  const meta = assigned ? DEPT_META[assigned] : null;

  const [file, setFile] = useState(null);
  const [department, setDepartment] = useState('');
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const inputRef = useRef(null);

  const submit = async (event) => {
    event.preventDefault();
    if (!file) {
      setError('Select or drop a file to ingest.');
      return;
    }
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const target = isAdmin ? department : assigned || '';
      const data = await api.ingest(file, target);
      setResult(data.document);
      setFile(null);
      if (inputRef.current) inputRef.current.value = '';
      onNodesChanged?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <div>
          <h1 className="page-title">Document Studio</h1>
          <p className="page-sub">Upload documents into the knowledge mesh. Every file is chunked, embedded and indexed against the node you are cleared to write to.</p>
        </div>
      </div>

      {isViewer && (
        <div className="alert alert-info" style={{ marginBottom: 'var(--gap)' }}>
          <Info size={15} aria-hidden="true" />
          <span>
            Read-only mode: the role {String(user?.role || '').toUpperCase()} has no ingestion privileges. Ingestion is
            restricted to department heads and administrators.
          </span>
        </div>
      )}

      <div style={{ display: 'grid', gridTemplateColumns: isAdmin ? '1fr 1fr' : '1fr', gap: 'var(--gap)', alignItems: 'start' }}>
        <section className="panel">
          <div className="panel-head">
            <h2 className="panel-title">Ingest a document</h2>
            <span className="panel-note">PDF · DOCX · MD · TXT</span>
          </div>
          <form className="panel-body" onSubmit={submit}>
            <div
              className={`dropzone${dragging ? ' drag-over' : ''}`}
              onClick={() => inputRef.current?.click()}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                if (e.dataTransfer.files.length) setFile(e.dataTransfer.files[0]);
              }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') inputRef.current?.click();
              }}
            >
              <Upload size={20} aria-hidden="true" style={{ marginBottom: 8 }} />
              <div>Drag &amp; drop a file here, or browse</div>
            </div>
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              className="hidden"
              style={{ display: 'none' }}
              onChange={(e) => e.target.files.length && setFile(e.target.files[0])}
            />

            {file && (
              <div className="file-preview" style={{ marginTop: 12 }}>
                <Upload size={16} aria-hidden="true" style={{ color: 'var(--faint)' }} />
                <span className="file-name">{file.name}</span>
                <span className="file-size">{(file.size / 1024).toFixed(1)} KB</span>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ marginLeft: 'auto' }}
                  onClick={() => {
                    setFile(null);
                    if (inputRef.current) inputRef.current.value = '';
                  }}
                  aria-label="Remove file"
                >
                  <X size={15} aria-hidden="true" />
                </button>
              </div>
            )}

            <div className="field" style={{ marginTop: 20 }}>
              {assigned ? (
                <>
                  <span className="field-label">Target department node (assigned)</span>
                  <div className="file-preview">
                    <span className="avatar" aria-hidden="true">
                      {meta?.icon || 'DX'}
                    </span>
                    <span>
                      <span className="file-name">{meta?.name || `${assigned.toUpperCase()} Node`}</span>
                      <span className="file-size" style={{ display: 'block' }}>
                        {meta?.desc || 'Department knowledge'}
                      </span>
                    </span>
                  </div>
                </>
              ) : (
                <>
                  <label className="field-label" htmlFor="ingest-dept">
                    Target department node {isAdmin ? '(super admin selector)' : ''}
                  </label>
                  <select
                    id="ingest-dept"
                    className="select"
                    value={department}
                    onChange={(e) => setDepartment(e.target.value)}
                    disabled={!isAdmin}
                  >
                    <option value="">Auto-detect department (from document content)</option>
                    {Object.entries(DEPT_META).map(([key, value]) => (
                      <option key={key} value={key}>
                        {value.name}
                      </option>
                    ))}
                  </select>
                </>
              )}
              <span className="field-label">
                {isViewer
                  ? 'You do not have write access to any knowledge node.'
                  : assigned
                    ? `Documents index automatically into your authorized ${assigned.toUpperCase()} node.`
                    : 'Select a specific target node or use auto-detect.'}
              </span>
            </div>

            {error && (
              <div className="alert alert-error" style={{ marginTop: 12 }} role="alert">
                {error}
              </div>
            )}

            <button type="submit" className="btn btn-accent btn-block" style={{ marginTop: 20, width: '100%' }} disabled={busy || isViewer}>
              {busy ? 'Indexing…' : 'Ingest & index into the mesh'}
            </button>
          </form>
        </section>

        {result && (
          <section className="panel">
            <div className="panel-head">
              <h2 className="panel-title">Ingested</h2>
              <span className="pill pill-positive">Indexed</span>
            </div>
            <div className="panel-body">
              <h3 style={{ margin: '0 0 8px', fontSize: 15 }}>{result.title}</h3>
              <div className="meta-grid">
                <div>
                  <span className="meta-label">Node</span>
                  <span className="meta-value">{String(result.department || '').toUpperCase()}</span>
                </div>
                <div>
                  <span className="meta-label">OKF doc id</span>
                  <span className="meta-value">{result.doc_id}</span>
                </div>
                <div>
                  <span className="meta-label">Chunks indexed</span>
                  <span className="meta-value">{result.chunks_count}</span>
                </div>
                <div>
                  <span className="meta-label">Quality score</span>
                  <span className="meta-value">{result.quality_score}</span>
                </div>
                <div>
                  <span className="meta-label">Ingested at</span>
                  <span className="meta-value">{result.ingested_at}</span>
                </div>
              </div>
              {(result.keywords || []).length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {result.keywords.map((keyword) => (
                    <span className="rail-node" key={keyword}>
                      #{keyword}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </section>
        )}

        {isAdmin && <StorageMounts onNodesChanged={onNodesChanged} />}
      </div>
    </>
  );
}

function StorageMounts({ onNodesChanged }) {
  const [data, setData] = useState(null);
  const [status, setStatus] = useState('Probing…');
  const [host, setHost] = useState('');
  const [port, setPort] = useState('8006');
  const [department, setDepartment] = useState('marketing');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    setStatus('Probing…');
    try {
      const response = await api.storage();
      setData(response);
      setStatus(`Live probe done. Mounted: ${(response.mounted_departments || []).join(', ') || 'none'}.`);
    } catch (err) {
      setStatus(`Storage probe failed: ${err.message}`);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const toggle = async (dept, enabled) => {
    setBusy(true);
    try {
      await api.toggleMount(dept, enabled);
      await load();
      onNodesChanged?.();
    } catch (err) {
      setStatus(`Mount error: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  const probe = async () => {
    if (!host.trim()) {
      setStatus('Enter a host IP first.');
      return;
    }
    setStatus(`Probing ${host}:${port}…`);
    try {
      const result = await api.probeRemote(host.trim(), Number(port), department);
      setStatus(
        result.online
          ? `${host}:${port} online · ${result.doc_count} chunks · ${result.latency_ms}ms, safe to mount.`
          : `${host}:${port} offline · ${result.error || ''}`
      );
    } catch (err) {
      setStatus(`Probe failed: ${err.message}`);
    }
  };

  const mount = async () => {
    if (!host.trim()) {
      setStatus('Enter a host IP first.');
      return;
    }
    setBusy(true);
    try {
      const result = await api.mountRemote(department, host.trim(), Number(port), token.trim());
      setStatus(`${result.message} Status: ${result.node_status}, chunks: ${result.doc_count}.`);
      await load();
      onNodesChanged?.();
    } catch (err) {
      setStatus(`Mount failed: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title">Storage mounts</h2>
        <button className="btn btn-secondary btn-sm" onClick={load}>
          Refresh
        </button>
      </div>
      <div className="panel-body">
        <p className="panel-note" style={{ marginTop: 0 }}>
          Mount existing ChromaDB partitions or a remote server. Mounted nodes appear on the overview.
        </p>

        <h3 style={{ fontSize: 13, fontWeight: 500, margin: '16px 0 8px' }}>Local partitions</h3>
        <div className="table-wrap">
          <table className="data-table">
            <tbody>
              {(data?.local_partitions || []).map((partition) => (
                <tr key={partition.path}>
                  <td>
                    <div className="mono">{partition.path}</div>
                    <div className="mono" style={{ marginTop: 2 }}>
                      {(partition.collections || []).map((c) => `${c.name} (${c.count})`).join(', ') || 'empty'}
                      {partition.error ? ` · ${partition.error}` : ''}
                    </div>
                  </td>
                  <td>
                    <span className={`pill ${partition.exists ? (partition.is_live ? 'pill-positive' : 'pill-neutral') : 'pill-negative'}`}>
                      {partition.exists ? (partition.is_live ? 'LIVE' : 'ON DISK') : 'MISSING'}
                    </span>
                  </td>
                </tr>
              ))}
              {data && !(data.local_partitions || []).length && (
                <tr>
                  <td className="mono">No partitions found.</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <h3 style={{ fontSize: 13, fontWeight: 500, margin: '16px 0 8px' }}>Remote servers</h3>
        <div className="table-wrap">
          <table className="data-table">
            <tbody>
              {(data?.remotes || []).map((remote) => (
                <tr key={remote.department}>
                  <td className="identity">{remote.display_name}</td>
                  <td>
                    <span className={`pill ${!remote.mounted ? 'pill-neutral' : remote.status === 'online' ? 'pill-positive' : 'pill-negative'}`}>
                      {remote.mounted ? String(remote.status).toUpperCase() : 'UNMOUNTED'}
                    </span>
                  </td>
                  <td className="mono">
                    {remote.kind === 'remote' && remote.host ? `${remote.host}:${remote.port}` : 'local partition'} ·{' '}
                    {remote.doc_count} chunks{remote.latency_ms ? ` · ${remote.latency_ms}ms` : ''}
                  </td>
                  <td className="num">
                    {remote.kind === 'local' ? (
                      <span className="panel-note">local</span>
                    ) : (
                      <button
                        className="btn btn-secondary btn-sm"
                        disabled={busy}
                        onClick={() => toggle(remote.department, !remote.mounted)}
                      >
                        {remote.mounted ? 'Unmount' : 'Mount'}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <h3 style={{ fontSize: 13, fontWeight: 500, margin: '16px 0 8px' }}>Mount a remote server</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 90px', gap: 8, marginBottom: 8 }}>
          <select className="select" value={department} onChange={(e) => setDepartment(e.target.value)} aria-label="Department">
            {Object.entries(DEPT_META).map(([key, value]) => (
              <option key={key} value={key}>
                {value.name}
              </option>
            ))}
          </select>
          <input className="input" value={host} onChange={(e) => setHost(e.target.value)} placeholder="host e.g. 192.168.1.12" />
          <input className="input" value={port} onChange={(e) => setPort(e.target.value)} inputMode="numeric" />
        </div>
        <input
          className="input"
          value={token}
          onChange={(e) => setToken(e.target.value)}
          placeholder="node auth token (leave empty to keep the current one)"
          style={{ marginBottom: 8 }}
        />
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button className="btn btn-secondary btn-sm" onClick={probe}>
            Probe
          </button>
          <button className="btn btn-sm" onClick={mount} disabled={busy}>
            Mount
          </button>
          <span className="panel-note">{status}</span>
        </div>
      </div>
    </section>
  );
}
