/**
 * Theme configuration — single source of truth for both themes.
 *
 * Everything the theme affects is here:
 *   - Page background & text
 *   - WebThreads colors (threads, core, glow)
 *   - Glass panel styling
 *   - Logo glow colors
 *
 * Edit the `LIGHT` palette freely — both `config` and the CSS variables
 * (`--bg`, `--text`, `--accent-ui`, etc.) are derived from it, so the CSS
 * in App.css / index.css picks the changes up automatically.
 */

export const DARK = {
  // Page + glass
  pageBg: '#0a0a0f',            // page background (behind the threads)
  text: '#fafafa',              // text color for labels, links
  accentUi: '#5cb3c9',          // focus ring, links (forgot / button hover accents)
  buttonBg: '#1b6c80',
  buttonText: '#ffffff',
  error: '#f87171',
  toggleBg: 'rgba(255, 255, 255, 0.1)',
  toggleBorder: 'rgba(255, 255, 255, 0.15)',

  // WebThreads background
  threadColors: ['#080808', '#020202'],  // the two thread gradient stops
  threadCore: '#FFFFFF',                 // brightest point of the wave
  threadBackground: 'transparent',       // canvas fill ('transparent' shows pageBg)
  threadBrightness: 0.6,
  pinchGlow: 0.0,               // brightness boost at the thread intersection (0 = off)
  flow: 1,                      // continuous left→right glow sweep (0 = off)

  // Logo glow
  glowSoft: '#faf7fa51',          // outer glow halo
  glowCore: '#cec6ed55',          // deep core glow
};

export const LIGHT = {
  // Page + glass  ── ADJUST THESE for light mode
  pageBg: '#fafafa',            // page background ('#fff' for pure white, '#f1f0ee' for warm, etc.)
  text: '#1a1a2e',              // text color for labels
  accentUi: '#1b6c80',          // focus ring, links
  buttonBg: '#1b6c80',
  buttonText: '#ffffff',
  error: '#dc2626',
  toggleBg: 'rgba(255, 255, 255, 0.9)',
  toggleBorder: 'rgba(26, 26, 46, 0.1)',

  // WebThreads background  ── ADJUST THESE for light mode
  threadColors: ['#000000', '#25232579'],  // thread gradient (e.g. ['#0ea5e9', '#22d3ee'] for cyan)
  threadCore: '#1a1a2e',                 // dark core reads better on a light page
  threadBackground: '#fafafa',           // must match pageBg when lightMode (opaque render)
  threadBrightness: 0.6,                 // raise to 0.8–1 for stronger threads
  pinchGlow: 0.0,               // brightness boost at the thread intersection (0 = off)
  flow: 1,                      // continuous left→right glow sweep (0 = off)

  // Logo glow  ── ADJUST THESE for light mode
  glowSoft: '#ffffff',          // outer halo
  glowCore: '#00000056',          // deep core
};

export const THEMES = { light: LIGHT, dark: DARK };

export function applyTheme(theme) {
  const t = THEMES[theme] ?? LIGHT;
  const root = document.documentElement;
  root.setAttribute('data-theme', theme);
  root.style.setProperty('--bg', t.pageBg);
  root.style.setProperty('--text', t.text);
  root.style.setProperty('--accent-ui', t.accentUi);
  root.style.setProperty('--button-bg', t.buttonBg);
  root.style.setProperty('--button-text', t.buttonText);
  root.style.setProperty('--error', t.error);
  root.style.setProperty('--toggle-bg', t.toggleBg);
  root.style.setProperty('--toggle-border', t.toggleBorder);
  return t;
}
