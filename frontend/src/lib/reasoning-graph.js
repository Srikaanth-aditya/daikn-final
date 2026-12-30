/**
 * The reasoning graph.
 *
 * Two rows in one canvas: the five pipeline stages on top (intent →
 * retrieval → compression → synthesis → verification) and the departmental
 * nodes below, with the live query path drawn between them. The stage
 * states come from the run in progress; the counts come from the telemetry
 * the API returns, so nothing on screen is invented.
 *
 * The palette follows the app theme, and the whole thing is a plain 2D
 * canvas — no library.
 */

const DEPT_ORDER = ['hr', 'finance', 'legal', 'operations', 'technical', 'marketing'];

const readVar = (name, fallback) => {
  if (typeof window === 'undefined') return fallback;
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
};

function palette() {
  const dark = document.documentElement.getAttribute('data-theme') === 'dark';
  return {
    dark,
    ink: readVar('--ink', dark ? '#ffffff' : '#131416'),
    faint: readVar('--faint', dark ? '#94949a' : '#a3a3a3'),
    muted: readVar('--muted', dark ? '#b4b4b8' : '#525252'),
    accent: readVar('--accent', '#1b6c80'),
    surface: readVar('--surface', dark ? '#111113' : '#ffffff'),
    raised: readVar('--raised', dark ? '#1a1a1d' : '#f4f6f8'),
    negative: readVar('--negative', '#c4242a'),
    positive: readVar('--positive', '#1e7b4f'),
    depts: dark
      ? { hr: '#ffffff', finance: '#d5dde3', legal: '#adb9c2', technical: '#8794a0', operations: '#68757f', marketing: '#51606a' }
      : { hr: '#000000', finance: '#373737', legal: '#525252', technical: '#737373', operations: '#8f8f8f', marketing: '#a3a3a3' },
  };
}

export class ReasoningGraph {
  constructor(canvas, { onHover } = {}) {
    this.canvas = canvas;
    if (!canvas) return;
    this.ctx = canvas.getContext('2d');
    this.onHover = onHover || (() => {});
    this.palette = palette();
    this.time = 0;
    this.particles = [];
    this.hovered = null;

    this.nodes = [];
    this.stageCounts = {};
    this.targets = [];
    this.blocked = [];
    this.offline = [];

    this.setupCanvas();
    this.setupEvents();
    this.animate = this.animate.bind(this);
    this.raf = requestAnimationFrame(this.animate);
  }

  destroy() {
    cancelAnimationFrame(this.raf);
    window.removeEventListener('resize', this.onResize);
    this.observer?.disconnect();
  }

  setTheme() {
    // The DOM theme is applied by the parent's effect, and React runs child
    // effects first — so read the palette on the next frame, once the
    // variables have actually flipped.
    requestAnimationFrame(() => {
      this.palette = palette();
      // the discs carry the theme's colours, so they have to be re-tinted too
      this.nodes.forEach((node) => {
        node.color = this.palette.depts[node.department] || this.palette.ink;
      });
    });
  }

  /** Node inventory: which departments exist, their status and chunk counts. */
  setNodes(nodes = [], user = null) {
    const isEmployee = user && user.role === 'employee';
    const visible = isEmployee ? ['hr', 'operations'] : DEPT_ORDER;
    this.nodes = visible.map((dept) => {
      const raw = (nodes || []).find((n) => n.department === dept) || {};
      const status = (raw.status || 'online').toLowerCase();
      return {
        department: dept,
        label: (raw.display_name || dept.toUpperCase()).replace(/\s*NODE\s*$/i, ''),
        chunks: raw.chunk_count ?? 0,
        accessible: raw.is_accessible !== false,
        offline: status === 'offline',
        color: this.palette.depts[dept] || this.palette.ink,
      };
    });
    this.recompute();
  }

  /** A run in progress: clear the path. */
  reset() {
    this.particles = [];
    this.targets = [];
    this.blocked = [];
    this.offline = [];
  }

  /** The finished run: real counts, real routing. */
  setResult(telemetry = {}, { started = false } = {}) {
    const t = telemetry || {};
    this.stageCounts = {
      retrieval: t.total_retrieved ?? 0,
      compression: t.total_filtered ?? 0,
      pruned: t.chunks_pruned ?? 0,
    };
    this.targets = t.target_departments || [];
    this.blocked = t.restricted_departments || [];
    this.offline = t.offline_departments || [];

    if (started) this.emitPath();
  }

  /** Send the query along the pipeline and down into the nodes. */
  emitPath() {
    this.particles = [];
    const targetNodes = this.nodes.filter((node) => node.accessible && this.targets.includes(node.department));
    const list = targetNodes.length ? targetNodes : this.nodes.filter((node) => node.accessible);
    list.forEach((node) => {
      for (let i = 0; i < 4; i++) {
        this.particles.push({
          from: 'stage',
          stage: 'retrieval',
          to: node.department,
          progress: Math.random() * 0.2,
          color: node.offline ? this.palette.faint : this.palette.accent,
          size: 3,
        });
      }
    });
  }

  canvasLeft() {
    return this.canvas.getBoundingClientRect().left;
  }

  /** The x of the Retrieval pill in the masthead (window coordinates). */
  setAnchor(x) {
    if (x == null || Math.abs(x - (this.anchorX ?? -1)) < 0.5) return;
    this.anchorX = x;
    this.recompute();
  }

  setupCanvas() {
    const parent = this.canvas.parentElement;
    const dpr = window.devicePixelRatio || 1;
    const rect = parent.getBoundingClientRect();
    const w = rect.width || 800;
    const h = rect.height || 260;

    this.canvas.width = w * dpr;
    this.canvas.height = h * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.width = w;
    this.height = h;
    this.recompute();
  }

  setupEvents() {
    this.onResize = () => this.setupCanvas();
    window.addEventListener('resize', this.onResize);
    // watch the canvas's own box — the window resize does not fire for every
    // layout change (rail collapse, device metrics, zoom)
    if (typeof ResizeObserver !== 'undefined') {
      this.observer = new ResizeObserver(() => this.setupCanvas());
      this.observer.observe(this.canvas.parentElement || this.canvas);
    }

    this.canvas.addEventListener('mousemove', (event) => {
      const rect = this.canvas.getBoundingClientRect();
      const mx = event.clientX - rect.left;
      const my = event.clientY - rect.top;

      let found = null;
      for (const node of this.nodes) {
          const box = this.nodeBox(node.department);
          if (box && Math.hypot(mx - box.cx, my - box.cy) <= box.r + 6) {
          found = { kind: 'node', id: node.department, label: node.label, node };
          break;
        }
      }

      const key = found ? `${found.kind}:${found.id}` : null;
      if (key !== this.hoverKey) {
        this.hoverKey = key;
        this.hovered = found;
        this.onHover(found);
      }
    });

    this.canvas.addEventListener('mouseleave', () => {
      this.hoverKey = null;
      this.hovered = null;
      this.onHover(null);
    });
  }

  /* geometry ------------------------------------------------------------ */

  recompute() {
    const pad = 28;

    // a narrow canvas cannot carry six labels — the discs stay, the text goes
    this.tiny = this.width < 560;

    // the fan starts at the Retrieval pill in the masthead, above the canvas
    this.anchorLocal =
      this.anchorX == null ? this.width / 2 : this.anchorX - this.canvasLeft();

    const nodeRowY = this.height - 42;
    const n = this.nodes.length;
    // the node row keeps a tighter span than the panel so the diagram reads
    // as one composition instead of six discs drifting apart
    const span = Math.min(this.width - pad * 2, 720);
    const nodeGap = n > 1 ? (span - 40) / (n - 1) : 0;
    const nodeStart = (this.width - span) / 2 + 20;
    this.nodes.forEach((node, index) => {
      node.cx = nodeStart + nodeGap * index;
      node.cy = nodeRowY;
      node.r = 11;
    });
  }

  stageBox(id) {
    const stage = this.stages.find((s) => s.id === id);
    return stage ? { x: stage.x, y: stage.y, w: stage.w, h: stage.h, cx: stage.cx, cy: stage.cy } : null;
  }

  nodeBox(department) {
    const node = this.nodes.find((n) => n.department === department);
    return node ? { cx: node.cx, cy: node.cy, r: node.r } : null;
  }

  /* painting ------------------------------------------------------------ */

  animate() {
    this.time += 0.02;
    this.ctx.clearRect(0, 0, this.width, this.height);
    this.drawGrid();
    this.drawNodes();
    this.drawPath();
    this.raf = requestAnimationFrame(this.animate);
  }

  drawGrid() {
    const ctx = this.ctx;
    ctx.save();
    ctx.globalAlpha = 0.08;
    ctx.fillStyle = this.palette.ink;
    const gap = 26;
    for (let gx = 0; gx < this.width; gx += gap) {
      for (let gy = 0; gy < this.height; gy += gap) ctx.fillRect(gx, gy, 1, 1);
    }
    ctx.restore();
  }


  drawNodes() {
    const ctx = this.ctx;

    // the fan drops from the Retrieval pill above the canvas into the nodes
    const anchorX = this.anchorLocal ?? this.width / 2;
    // on a dark ground the fan needs more than a 12% hairline to be seen
    const idleAlpha = this.palette.dark ? 0.38 : 0.12;
    const liveAlpha = this.palette.dark ? 0.7 : 0.45;
    this.nodes.forEach((node) => {
      const live = this.targets.includes(node.department);
      ctx.save();
      ctx.strokeStyle = live ? this.palette.accent : this.palette.dark ? this.palette.muted : this.palette.ink;
      ctx.globalAlpha = live ? liveAlpha : idleAlpha;
      ctx.lineWidth = live ? 1.5 : 1;
      ctx.setLineDash(live ? [4, 6] : []);
      ctx.beginPath();
      ctx.moveTo(anchorX, 0);
      ctx.bezierCurveTo(anchorX, 26, node.cx, node.cy - 40, node.cx, node.cy - node.r - 6);
      ctx.stroke();
      ctx.restore();
    });

    this.nodes.forEach((node) => {
      const isHovered = this.hovered && this.hovered.kind === 'node' && this.hovered.id === node.department;
      const live = this.targets.includes(node.department);
      const blocked = this.blocked.includes(node.department);

      ctx.save();
      ctx.globalAlpha = node.accessible ? (isHovered ? 1 : 0.9) : 0.3;
      ctx.fillStyle = node.accessible ? node.color : this.palette.surface;
      ctx.beginPath();
      ctx.arc(node.cx, node.cy, node.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = node.offline ? this.palette.negative : node.accessible ? this.palette.ink : this.palette.faint;
      ctx.lineWidth = live ? 2 : 1.5;
      ctx.stroke();

      if (isHovered) {
        ctx.globalAlpha = 0.5;
        ctx.strokeStyle = this.palette.accent;
        ctx.beginPath();
        ctx.arc(node.cx, node.cy, node.r + 5, 0, Math.PI * 2);
        ctx.stroke();
      }
      ctx.restore();

      if (this.tiny) return;

      ctx.save();
      ctx.fillStyle = node.offline
        ? this.palette.negative
        : node.accessible
          ? this.palette.ink
          : this.palette.faint;
      ctx.font = '500 10px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(node.label, node.cx, node.cy + node.r + 12);

      ctx.fillStyle = node.accessible ? this.palette.muted : this.palette.faint;
      ctx.font = '8.5px ui-monospace, monospace';
      const status = blocked
        ? 'BLOCKED'
        : node.offline
          ? 'OFFLINE'
          : node.accessible
            ? `${node.chunks} chunks`
            : 'RESTRICTED';
      ctx.fillText(status, node.cx, node.cy + node.r + 22);
      ctx.restore();
    });
  }

  drawPath() {
    const ctx = this.ctx;
    const anchorX = this.anchorLocal ?? this.width / 2;

    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      p.progress += 0.022;
      if (p.progress >= 1) {
        this.particles.splice(i, 1);
        continue;
      }
      const node = this.nodes.find((n) => n.department === p.to);
      if (!node) {
        this.particles.splice(i, 1);
        continue;
      }
      const t = p.progress;
      // quadratic bezier from the retrieval pill down to the node
      const x0 = anchorX;
      const y0 = 0;
      const x1 = node.cx;
      const y1 = node.cy - node.r - 6;
      const cx = (x0 + x1) / 2;
      const cy = (y0 + y1) / 2 + 10;
      const x = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * cx + t * t * x1;
      const y = (1 - t) * (1 - t) * y0 + 2 * (1 - t) * t * cy + t * t * y1;

      ctx.save();
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.arc(x, y, p.size, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }
  }
}

