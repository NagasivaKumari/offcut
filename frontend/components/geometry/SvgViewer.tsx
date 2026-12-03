"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Icon from "@/components/ui/Icon";

/**
 * Zoom and pan viewer for an SVG document produced by the backend. The SVG is
 * shown through an <img> with a blob URL, so its markup is never injected
 * into the page.
 */
export default function SvgViewer({ svg, label }: { svg: string; label: string }) {
  const [url, setUrl] = useState<string | null>(null);
  const [view, setView] = useState({ scale: 1, x: 0, y: 0 });
  const frame = useRef<HTMLDivElement>(null);
  const img = useRef<HTMLImageElement>(null);
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);

  useEffect(() => {
    const u = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" }));
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [svg]);

  const fit = useCallback(() => {
    const f = frame.current;
    const i = img.current;
    if (!f || !i || !i.naturalWidth) return;
    const s = Math.min(f.clientWidth / i.naturalWidth, f.clientHeight / i.naturalHeight) * 0.95;
    setView({ scale: s, x: (f.clientWidth - i.naturalWidth * s) / 2, y: (f.clientHeight - i.naturalHeight * s) / 2 });
  }, []);

  const zoom = useCallback((factor: number, cx?: number, cy?: number) => {
    const f = frame.current;
    if (!f) return;
    const px = cx ?? f.clientWidth / 2;
    const py = cy ?? f.clientHeight / 2;
    setView((v) => {
      const scale = Math.min(40, Math.max(0.05, v.scale * factor));
      const k = scale / v.scale;
      return { scale, x: px - (px - v.x) * k, y: py - (py - v.y) * k };
    });
  }, []);

  useEffect(() => {
    const f = frame.current;
    if (!f) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = f.getBoundingClientRect();
      zoom(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
    };
    f.addEventListener("wheel", onWheel, { passive: false });
    return () => f.removeEventListener("wheel", onWheel);
  }, [zoom]);

  function onKey(e: React.KeyboardEvent) {
    const step = 40;
    const moves: Record<string, [number, number]> = { ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] };
    if (moves[e.key]) {
      e.preventDefault();
      const [dx, dy] = moves[e.key];
      setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }));
    } else if (e.key === "+" || e.key === "=") zoom(1.25);
    else if (e.key === "-") zoom(0.8);
    else if (e.key === "0") fit();
  }

  return (
    <div className="viewer">
      <div className="viewer__tools" role="toolbar" aria-label={`${label} view controls`}>
        <button type="button" className="icon-btn" onClick={() => zoom(1.25)} aria-label="Zoom in"><Icon name="zoomIn" /></button>
        <button type="button" className="icon-btn" onClick={() => zoom(0.8)} aria-label="Zoom out"><Icon name="zoomOut" /></button>
        <button type="button" className="icon-btn" onClick={fit} aria-label="Fit to screen"><Icon name="fit" /></button>
        <span className="viewer__scale mono" aria-live="polite">{Math.round(view.scale * 100)} %</span>
      </div>
      <div
        ref={frame}
        className="viewer__frame"
        tabIndex={0}
        role="application"
        aria-label={`${label}. Drag or use arrow keys to pan, plus and minus to zoom, 0 to fit.`}
        onKeyDown={onKey}
        onPointerDown={(e) => {
          (e.target as Element).setPointerCapture?.(e.pointerId);
          drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y }));
        }}
        onPointerUp={() => (drag.current = null)}
        onPointerCancel={() => (drag.current = null)}
      >
        {url && (
          // eslint-disable-next-line @next/next/no-img-element -- blob URL of backend SVG
          <img
            ref={img}
            src={url}
            alt={label}
            draggable={false}
            onLoad={fit}
            style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.scale})` }}
          />
        )}
      </div>
    </div>
  );
}
