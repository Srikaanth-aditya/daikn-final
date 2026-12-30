import { useCallback, useEffect, useRef, useState } from 'react';
import WebThreads from './components/WebThreads';
import { Sun, Moon } from 'lucide-react';
import { applyTheme, THEMES } from './theme';
import { useAuth } from './hooks/useAuth';
import { useConversations } from './hooks/useConversations';
import { api } from './api';
import LoginView from './components/login/LoginView';
import Masthead from './components/shell/Masthead';
import HistoryRail from './components/shell/HistoryRail';
import EvaluationRail from './components/shell/EvaluationRail';
import DetailSheet from './components/dashboard/DetailSheet';
import Overview from './components/dashboard/Overview';
import ReasoningGraphPanel from './components/dashboard/ReasoningGraphPanel';
import Conflicts from './components/dashboard/Conflicts';
import Studio from './components/dashboard/Studio';
import Audit from './components/dashboard/Audit';
import Benchmark from './components/dashboard/Benchmark';
import ResolveModal from './components/dashboard/ResolveModal';
import ClearanceModal from './components/dashboard/ClearanceModal';
import SidecarDrawer from './components/dashboard/SidecarDrawer';
import './App.css';
import './styles/app.css';

function ThemeToggle({ theme, onChange }) {
  const isDark = theme === 'dark';
  return (
    <button
      onClick={() => onChange(isDark ? 'light' : 'dark')}
      className="vt-toggle"
      aria-label={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
      aria-pressed={isDark}
    >
      <span className="toggle-icons" aria-hidden="true">
        <Sun size={20} className="icon-sun" />
        <Moon size={20} className="icon-moon" />
      </span>
    </button>
  );
}

export default function App() {
  const { user, status, login, logout, isAdmin } = useAuth();
  const {
    conversations,
    active,
    activeId,
    setActiveId,
    newConversation,
    appendTurn,
    updateTurn,
    removeConversation,
  } = useConversations(user?.username);

  const [theme, setTheme] = useState(() => {
    if (typeof window === 'undefined') return 'light';
    const saved = localStorage.getItem('theme');
    if (saved) return saved;
    return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });

  const [tab, setTab] = useState('overview');
  const [nodes, setNodes] = useState([]);
  const [conflictCount, setConflictCount] = useState(0);
  const [introProgress, setIntroProgress] = useState(0);
  const [loginError, setLoginError] = useState(null);
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginMounted, setLoginMounted] = useState(true);
  const [loginAway, setLoginAway] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [metricsOpen, setMetricsOpen] = useState(false);
  const [expandedTurnId, setExpandedTurnId] = useState(null);
  const [stage, setStage] = useState(null);
  const [detailTurn, setDetailTurn] = useState(null);
  const [wipe, setWipe] = useState(null);
  const [anchorX, setAnchorX] = useState(null);
  const [activeConflict, setActiveConflict] = useState(null);
  const [clearanceRecord, setClearanceRecord] = useState(null);
  const [drawerRequest, setDrawerRequest] = useState(null);
  const graphApi = useRef(null);
  const overviewApi = useRef(null);
  const booted = useRef(false);

  // The theme crossfade duration lives in one place: the --theme-fade CSS
  // token in src/index.css. The canvas reads it so the background morph and
  // the UI crossfade always run on the same clock.
  const [themeFadeMs] = useState(() => {
    if (typeof window === 'undefined') return 380;
    const raw = getComputedStyle(document.documentElement).getPropertyValue('--theme-fade').trim();
    if (raw.endsWith('ms')) return parseFloat(raw) || 380;
    if (raw.endsWith('s')) return (parseFloat(raw) || 0.38) * 1000;
    const parsed = parseFloat(raw);
    return Number.isFinite(parsed) ? parsed : 380;
  });

  useEffect(() => {
    localStorage.setItem('theme', theme);
    applyTheme(theme);
  }, [theme]);

  // Session lifecycle: a restored session lands on the app directly, a fresh
  // sign-in slides the login layer up, a sign-out slides it back down.
  useEffect(() => {
    if (status === 'loading') return undefined;
    if (!booted.current) {
      booted.current = true;
      if (status === 'authenticated') {
        // oxlint-disable-next-line react/set-state-in-effect
        setLoginMounted(false);
      }
      return undefined;
    }
    if (status === 'authenticated') {
      // oxlint-disable-next-line react/set-state-in-effect
      setLoginAway(true);
      const timer = setTimeout(() => setLoginMounted(false), 460);
      return () => clearTimeout(timer);
    }
    // oxlint-disable-next-line react/set-state-in-effect
    setLoginMounted(true);
    // oxlint-disable-next-line react/set-state-in-effect
    setLoginAway(true);
    const frame = requestAnimationFrame(() => setLoginAway(false));
    return () => cancelAnimationFrame(frame);
  }, [status]);

  const loadNodes = useCallback(async () => {
    try {
      const data = await api.nodes();
      setNodes(data.nodes || []);
    } catch {
      setNodes([]);
    }
  }, []);

  useEffect(() => {
    if (status !== 'authenticated') return;
    // oxlint-disable-next-line react/set-state-in-effect
    loadNodes();
    api
      .conflicts('ACTIVE')
      .then((data) => setConflictCount(data.metrics?.active || 0))
      .catch(() => {});
  }, [status, loadNodes]);

  const handleLogin = async (username, password) => {
    setLoginBusy(true);
    setLoginError(null);
    try {
      await login(username, password);
    } catch (err) {
      setLoginError(err.message);
    } finally {
      setLoginBusy(false);
    }
  };

  // The theme switch is a wipe: a curtain in the incoming theme sweeps in,
  // the app swaps under it, then the curtain sweeps away. The DOM never
  // repaints in front of the user.
  const changeTheme = (next) => {
    if (next === theme || wipe) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setTheme(next);
      return;
    }
    setWipe({ target: next, phase: 'in' });
    window.setTimeout(() => {
      setTheme(next);
      setWipe({ target: next, phase: 'out' });
    }, 260);
  };

  const handleIntroProgress = useCallback((progress) => {
    setIntroProgress(Math.round(progress * 100) / 100);
  }, []);

  const isDark = theme === 'dark';
  const t = THEMES[theme];

  const config = {
    colors: t.threadColors,
    coreColor: t.threadCore,
    backgroundColor: t.threadBackground === 'transparent' ? t.pageBg : t.threadBackground,
    lightMode: !isDark,
    threadCount: 6,
    spread: 0.18,
    speed: 0.2,
    frequency: 5,
    taper: 1,
    position: 0.7,
    pinch: 0.5,
    nodes: 1,
    angle: 0,
    glow: 0.02,
    falloff: 0.6,
    thickness: 1.1,
    brightness: t.threadBrightness,
    pinchGlow: t.pinchGlow,
    flow: t.flow,
    themeFade: themeFadeMs,
    opacity: 1,
    depth: 0,
    pulses: 0,
    mirror: true,
    shimmer: false,
    fade: 0,
    grain: 0.05,
    intro: true,
    mouseInteraction: true,
    mouseStrength: 0.5,
    pulseOnClick: true,
    paused: false,
    onIntroProgress: handleIntroProgress,
  };

  const turns = active?.turns || [];
  // the graph shows the last answer's real numbers
  const lastRun = [...turns].reverse().find((turn) => turn.status === 'answered') || null;

  // The cockpit writes into the active conversation; if there is none yet,
  // the first question opens one.
  const appendToConversation = (turn) => {
    const id = activeId || newConversation();
    appendTurn(id, turn);
    return id;
  };

  return (
    <>
      {status === 'authenticated' && (
        <div className={`app-shell${tab === 'overview' ? ' with-rails' : ''}`}>
          {tab === 'overview' && (
            /* the topology sits under the mark, across the whole app — the
               conversation gets the space below it */
            <div className="app-band">
              <ReasoningGraphPanel
                nodes={nodes}
                user={user}
                theme={theme}
                apiRef={graphApi}
                run={lastRun}
                anchorX={anchorX}
              />
            </div>
          )}

          {tab === 'overview' && (
            <HistoryRail
              conversations={conversations}
              activeId={activeId}
              onSelect={setActiveId}
              onNew={newConversation}
              onDelete={removeConversation}
              open={historyOpen}
              onClose={() => setHistoryOpen(false)}
            />
          )}

          <Masthead
            tab={tab}
            onTab={(next) => {
              setTab(next);
              setHistoryOpen(false);
              setMetricsOpen(false);
            }}
            user={user}
            conflictCount={conflictCount}
            theme={theme}
            onThemeChange={changeTheme}
            onLogout={logout}
            stage={stage}
            onAnchorChange={setAnchorX}
            nodesOnline={nodes.filter((n) => n.status === 'online').length}
            nodesTotal={nodes.length}
          />

          <div className="app-main">
            <div className={`app-sheet${tab === 'overview' ? ' chat-sheet' : ''}`}>
              {tab === 'overview' && (
                <Overview
                  user={user}
                  graphApi={graphApi}
                  apiRef={overviewApi}
                  onStage={setStage}
                  turns={turns}
                  onAppendTurn={appendToConversation}
                  onUpdateTurn={updateTurn}
                  onNewConversation={newConversation}
                />
              )}
              {tab === 'conflicts' && user?.role !== 'employee' && (
                <div style={{ padding: 'var(--pad)' }}>
                  <Conflicts
                    onOpenConflict={setActiveConflict}
                    onCountChange={setConflictCount}
                  />
                </div>
              )}
              {tab === 'studio' && user?.role !== 'employee' && (
                <div style={{ padding: 'var(--pad)' }}>
                  <Studio user={user} isAdmin={isAdmin} onNodesChanged={loadNodes} />
                </div>
              )}
              {tab === 'audit' && user?.role !== 'employee' && (
                <div style={{ padding: 'var(--pad)' }}>
                  <Audit isAdmin={isAdmin} />
                </div>
              )}
              {tab === 'benchmark' && isAdmin && (
                <div style={{ padding: 'var(--pad)' }}>
                  <Benchmark />
                </div>
              )}
            </div>
          </div>

          {tab === 'overview' && (
            <EvaluationRail
              turns={turns}
              expandedId={expandedTurnId}
              onToggle={(turn) => {
                setExpandedTurnId((id) => (id === turn.id ? null : turn.id));
                overviewApi.current?.scrollToTurn(turn.id);
              }}
              open={metricsOpen}
              onOpenDetail={setDetailTurn}
              onOpenSource={(source, index) => {
                if (source.can_deepdive) {
                  setDrawerRequest({
                    department: source.department,
                    sourceFile: source.source_file,
                    title: source.title,
                    snippet: source.chunk_snippet || '',
                    index,
                  });
                } else {
                  setClearanceRecord({ department: source.department, title: source.title });
                }
              }}
            />
          )}
        </div>
      )}

      {loginMounted && (
        <div className={`login-layer${loginAway ? ' away' : ''}`}>
          <div style={{ position: 'absolute', inset: 0 }}>
            <WebThreads {...config} />
          </div>

          <div
            className="glass-login-wrapper"
            style={{
              left: `${config.pinch * 100}%`,
              top: `${(config.position - 0.21) * 100}%`,
              opacity: Math.min(1, Math.max(0, (introProgress - 0.6) / 0.4)),
              pointerEvents: introProgress >= 0.6 ? 'auto' : 'none',
            }}
          >
            <LoginView onSubmit={handleLogin} error={loginError} busy={loginBusy} />
          </div>

          <div className="overlay">
            <ThemeToggle theme={theme} onChange={setTheme} />
          </div>
        </div>
      )}

      {wipe && (
        <div
          className={`theme-curtain ${wipe.phase}`}
          data-theme={wipe.target}
          aria-hidden="true"
          onAnimationEnd={(event) => {
            if (event.animationName === 'curtain-out') setWipe(null);
          }}
        />
      )}

      <DetailSheet
        turn={detailTurn}
        onClose={() => setDetailTurn(null)}
        onOpenSource={(source, index) => {
          if (source.can_deepdive) {
            setDrawerRequest({
              department: source.department,
              sourceFile: source.source_file,
              title: source.title,
              snippet: source.chunk_snippet || '',
              index,
            });
          } else {
            setClearanceRecord({ department: source.department, title: source.title });
          }
        }}
      />

      <ResolveModal
        conflict={activeConflict}
        onClose={() => setActiveConflict(null)}
        onResolved={() => {
          api
            .conflicts('ACTIVE')
            .then((data) => setConflictCount(data.metrics?.active || 0))
            .catch(() => {});
        }}
      />

      <ClearanceModal record={clearanceRecord} onClose={() => setClearanceRecord(null)} />

      <SidecarDrawer
        key={`${drawerRequest?.department || ''}-${drawerRequest?.title || ''}`}
        request={drawerRequest}
        onClose={() => setDrawerRequest(null)}
      />
    </>
  );
}
