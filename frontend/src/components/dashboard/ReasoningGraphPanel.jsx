import { useEffect, useRef, useState } from 'react';
import { ReasoningGraph } from '../../lib/reasoning-graph';

/** The reasoning graph: the pipeline on top, the nodes below, the query path between. */
export default function ReasoningGraphPanel({ nodes, user, theme, apiRef, run, anchorX }) {
  const canvasRef = useRef(null);
  const graphRef = useRef(null);
  const [hud, setHud] = useState(null);

  useEffect(() => {
    graphRef.current = new ReasoningGraph(canvasRef.current, { onHover: setHud });
    if (apiRef) apiRef.current = graphRef.current;
    return () => {
      graphRef.current?.destroy();
      if (apiRef) apiRef.current = null;
    };
  }, [apiRef]);

  useEffect(() => {
    graphRef.current?.setNodes(nodes, user);
  }, [nodes, user]);

  useEffect(() => {
    graphRef.current?.setTheme();
  }, [theme]);

  useEffect(() => {
    graphRef.current?.setAnchor(anchorX);
  }, [anchorX]);

  // The finished run paints its real counts onto the graph.
  useEffect(() => {
    if (!run) return;
    graphRef.current?.setResult(run.telemetry || {}, { started: true });
  }, [run]);

  return (
    <section className="graph-panel" aria-label="Reasoning graph">
      <div className="graph-canvas-wrap">
        <canvas ref={canvasRef} role="img" aria-label="Reasoning pipeline and knowledge nodes" />

        {hud && (
          <div className="graph-hud">
            <div className="graph-hud-head">
              <span className="graph-hud-name">{hud.label}</span>
              {hud.kind === 'stage' ? (
                <span className={`pill ${hud.state === 'done' ? 'pill-positive' : hud.state === 'running' ? 'pill-accent' : 'pill-neutral'}`}>
                  {hud.state}
                </span>
              ) : (
                <span className={`pill ${hud.node.accessible ? 'pill-positive' : 'pill-neutral'}`}>
                  {hud.node.accessible ? 'AUTHORIZED' : 'RESTRICTED'}
                </span>
              )}
            </div>
            <div className="graph-hud-row">
              <span>Indexed chunks</span>
              <span className="val">{hud.node.accessible ? hud.node.chunks : 'hidden'}</span>
            </div>
            <div className="graph-hud-row">
              <span>Status</span>
              <span className="val">{hud.node.offline ? 'offline' : hud.node.accessible ? 'online' : 'blocked'}</span>
            </div>
          </div>
        )}
      </div>

    </section>
  );
}
