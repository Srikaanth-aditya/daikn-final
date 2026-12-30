import { useState } from 'react';
import { AlertCircle, Loader } from 'lucide-react';
import { THEMES } from '../../theme';

/**
 * The DAIKN sign-in panel — the WebThreads background, the glowing mark and
 * the two pill bars, sitting at the thread convergence point.
 */
export default function LoginView({ onSubmit, error, busy }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState({});

  const glowFor = (vars, intensity) => `
    drop-shadow(0 0 ${8 * intensity}px ${vars.glowSoft}) /* taste-skill-ignore: the mark's glow is the product's signature */
    drop-shadow(0 0 ${24 * intensity}px ${vars.glowSoft})
    drop-shadow(0 0 ${48 * intensity}px ${vars.glowCore})
  `.trim();

  const handleSubmit = (event) => {
    event.preventDefault();
    // The server owns the credential policy — the client only checks that
    // the fields are filled in, and shows whatever the server says.
    const next = {};
    if (!username.trim()) next.username = 'Username is required';
    if (!password) next.password = 'Password is required';
    setErrors(next);
    if (Object.keys(next).length === 0) onSubmit(username.trim(), password);
  };
  return (
    <div className="glass-login-content">
      <h1 className="sr-only">DAIKN — Distributed AI Knowledge Network</h1>

      {/* Both logo variants stacked — they crossfade with the theme, each
          carrying its own glow colours, so the mark never hard-cuts */}
      <div className="logo-stack">
        <img
          src="/daikn-light.png"
          alt="DAIKN"
          className="glass-login-logo logo-light"
          style={{ filter: glowFor(THEMES.light, 1) }}
        />
        <img
          src="/daikn-dark.png"
          alt=""
          aria-hidden="true"
          className="glass-login-logo logo-dark"
          style={{ filter: glowFor(THEMES.dark, 1) }}
        />
      </div>

      <form onSubmit={handleSubmit} className="login-stack" aria-label="Sign in">
        <div className="glass-bar">
          <div className={`static-bar ${errors.username ? 'bar-error' : ''}`}>
            <input
              id="username"
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="bar-input"
              placeholder="Username"
              autoComplete="username"
              aria-label="Username"
            />
          </div>
          {errors.username && (
            <span className="form-error" role="alert">
              {errors.username}
            </span>
          )}
        </div>

        <div className="glass-bar">
          <div className={`static-bar ${errors.password ? 'bar-error' : ''}`}>
            <input
              id="password"
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="bar-input"
              placeholder="Password"
              autoComplete="current-password"
              aria-label="Password"
            />
          </div>
          {errors.password && (
            <span className="form-error" role="alert">
              {errors.password}
            </span>
          )}
        </div>

        {/* The error lives in a reserved slot, so a failed attempt never moves
            the button or the fields. */}
        <div className="login-error-slot" role="status" aria-live="polite">
          {error && (
            <span className="alert alert-error">
              <AlertCircle size={15} aria-hidden="true" />
              <span>{error}</span>
            </span>
          )}
        </div>

        <button type="submit" className="login-btn" disabled={busy}>
          {busy ? <Loader size={15} className="spin" /> : null}
          <span>{busy ? 'Signing in…' : 'Log In'}</span>
        </button>
      </form>
    </div>
  );
}
