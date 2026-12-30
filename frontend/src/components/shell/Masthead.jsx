import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Zap, RefreshCw, FolderPlus, ShieldCheck, FlaskConical, Sun, Moon, LogOut } from 'lucide-react';
import { initials } from '../../lib/format';

const DESTINATIONS = [
  { id: 'overview', label: 'Query', icon: Zap },
  { id: 'conflicts', label: 'Conflicts', icon: RefreshCw },
  { id: 'studio', label: 'Studio', icon: FolderPlus },
  { id: 'audit', label: 'Audit', icon: ShieldCheck },
  { id: 'benchmark', label: 'Evaluation', icon: FlaskConical, adminOnly: true },
];

// An employee may only ask questions: the other destinations belong to the
// roles that manage the network.
const isVisible = (item, user) => {
  if (item.adminOnly && user?.role !== 'admin') return false;
  if (user?.role === 'employee') return item.id === 'overview';
  return true;
};

/* The pipeline, in the order the reasoning actually happens. The mark takes
   the middle slot — the point where retrieved records become an answer. */
const STAGES = [
  { id: 'intent', label: 'Intent' },
  { id: 'retrieval', label: 'Retrieval' },
  { id: 'synthesis', label: 'Synthesis' },
  { id: 'verification', label: 'Verification' },
];

/**
 * The masthead: destinations on the left, the reasoning pipeline with the
 * DAIKN mark at its pivot in the middle, the account on the right.
 */
export default function Masthead({ tab, onTab, user, conflictCount, theme, onThemeChange, onLogout, stage, onAnchorChange, nodesOnline, nodesTotal }) {
  const isDark = theme === 'dark';
  const [pressed, setPressed] = useState(false);
  const retrievalRef = useRef(null);
  const markRef = useRef(null);

  // The mesh draws its fan from the Retrieval pill, so it needs to know where
  // that pill is on screen.
  const reportAnchor = useCallback(() => {
    if (!onAnchorChange) return;
    const pill = retrievalRef.current?.getBoundingClientRect();
    // on a phone the pills are gone — the fan falls back to the mark
    const box = pill?.width ? pill : markRef.current?.getBoundingClientRect();
    if (box) onAnchorChange(box.left + box.width / 2);
  }, [onAnchorChange]);

  useLayoutEffect(reportAnchor, [reportAnchor, stage?.id]);

  useEffect(() => {
    window.addEventListener('resize', reportAnchor);
    return () => window.removeEventListener('resize', reportAnchor);
  }, [reportAnchor]);

  const currentIndex = STAGES.findIndex((s) => s.id === stage?.id);
  const stateOf = (index) => {
    if (currentIndex < 0) return 'idle';
    if (index < currentIndex) return 'done';
    if (index > currentIndex) return 'idle';
    return stage?.state || 'idle';
  };

  const pill = (stageDef, index) => (
    <span key={stageDef.id} className={`stage-pill ${stateOf(index)}`}>
      {stageDef.label}
    </span>
  );

  return (
    <header className="app-topbar">
      <div className="masthead-nav">
        {DESTINATIONS.filter((item) => isVisible(item, user)).map((item) => {
          const Icon = item.icon;
          const count = item.id === 'conflicts' ? conflictCount : 0;
          return (
            <button
              key={item.id}
              className={`masthead-link${tab === item.id ? ' active' : ''}`}
              onClick={() => onTab(item.id)}
              aria-current={tab === item.id ? 'page' : undefined}
            >
              <Icon size={15} aria-hidden="true" />
              <span>{item.label}</span>
              {count > 0 && <span className="count">{count}</span>}
            </button>
          );
        })}
      </div>

      <div className="masthead-pipeline" role="status" aria-label="Reasoning pipeline">
        {pill(STAGES[0], 0)}
        <span className="stage-link" aria-hidden="true" />
        <span className="stage-pill-wrap" ref={retrievalRef}>
          {pill(STAGES[1], 1)}
        </span>
        <span className="stage-link" aria-hidden="true" />
        <span className="masthead-mark-wrap" ref={markRef}>
          <img
            className="masthead-mark"
            src={isDark ? '/daikn-lockup-dark.png' : '/daikn-lockup-light.png'}
            alt="DAIKN — Distributed AI Knowledge Network"
          />
          {/* hover the logo and it spells itself out */}
          <span className="masthead-mark-full" aria-hidden="true">
            Distributed AI Knowledge Network
          </span>
        </span>
        <span className="stage-link" aria-hidden="true" />
        {pill(STAGES[2], 2)}
        <span className="stage-link" aria-hidden="true" />
        {pill(STAGES[3], 3)}
      </div>

      <div className="masthead-right">
        <span className="node-status">
          <span className="pulse-dot" aria-hidden="true" />
          {nodesOnline} of {nodesTotal} nodes online
        </span>
        <button
          className="vt-toggle"
          onClick={() => {
            setPressed(true);
            onThemeChange(isDark ? 'light' : 'dark');
            setTimeout(() => setPressed(false), 200);
          }}
          aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
          aria-pressed={isDark}
          data-pressed={pressed ? 'true' : undefined}
        >
          <span className="toggle-icons" aria-hidden="true">
            <Sun size={18} className="icon-sun" />
            <Moon size={18} className="icon-moon" />
          </span>
        </button>
        <div className="masthead-account">
          <div className="avatar" aria-hidden="true">
            {initials(user?.name || user?.username)}
          </div>
          <span className="masthead-account-name">{user?.name || user?.username}</span>
          <button className="btn btn-ghost btn-sm" onClick={onLogout} title="Log out" aria-label="Log out">
            <LogOut size={15} aria-hidden="true" />
          </button>
        </div>
      </div>
    </header>
  );
}
