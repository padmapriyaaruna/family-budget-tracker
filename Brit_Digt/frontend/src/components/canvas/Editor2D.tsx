'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import type { Product } from '@/types';

// Canvas scale: display pixels per millimetre
const PX_PER_MM = 3.5;

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type FabricCanvas = any;

export interface Editor2DProps {
  product: Product;
  /**
   * 'b2c' — fully unlocked free-form canvas (default).
   * 'b2b' — locked brand template: structural guide objects cannot be moved,
   *          and brand-element layers marked __brand__ are non-selectable.
   */
  mode?: 'b2c' | 'b2b';
  /** Called whenever the canvas state changes (for Redux dispatch). */
  onUpdate?: (canvasJson: object) => void;
  /**
   * Called once the Fabric canvas is ready.
   * Provides a getter for the current JSON and a ref to the underlying <canvas> element
   * (used by Viewer3D as a live WebGL texture source).
   */
  onReady?: (getJson: () => object, canvasEl: HTMLCanvasElement | null) => void;
}

export default function Editor2D({ product, mode = 'b2c', onUpdate, onReady }: Editor2DProps) {
  const canvasRef    = useRef<HTMLCanvasElement>(null);
  const fabricRef    = useRef<FabricCanvas>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [fabricLoaded, setFabricLoaded]     = useState(false);
  const [activeColor, setActiveColor]       = useState('#1a1a2e');
  const [activeFontSize, setActiveFontSize] = useState(24);
  const [history, setHistory]               = useState<string[]>([]);

  // Derived dimensions
  const widthMm  = parseFloat(product.width_mm);
  const heightMm = parseFloat(product.height_mm);
  const bleedMm  = parseFloat(product.bleed_mm);
  const safeMm   = parseFloat(product.safe_zone_mm ?? '3');

  const displayW = Math.min(widthMm  * PX_PER_MM + bleedMm * PX_PER_MM * 2, 800);
  const displayH = Math.min(heightMm * PX_PER_MM + bleedMm * PX_PER_MM * 2, 500);
  const bleedPx  = bleedMm * PX_PER_MM;
  const safePx   = safeMm  * PX_PER_MM;

  // ── Initialise Fabric.js (client-side dynamic import — avoids SSR failures) ──
  useEffect(() => {
    if (!canvasRef.current || typeof window === 'undefined') return;

    let isMounted = true;

    (async () => {
      const { fabric } = await import('fabric');
      if (!isMounted || !canvasRef.current) return;

      const canvas = new fabric.Canvas(canvasRef.current, {
        width:                  displayW,
        height:                 displayH,
        backgroundColor:        '#ffffff',
        selection:              true,
        preserveObjectStacking: true,
      });

      fabricRef.current = canvas;

      // ── Bleed guide — red dashed rectangle ─────────────────────────
      canvas.add(
        new fabric.Rect({
          left:            bleedPx,
          top:             bleedPx,
          width:           displayW - bleedPx * 2,
          height:          displayH - bleedPx * 2,
          fill:            'transparent',
          stroke:          '#FF4444',
          strokeWidth:     1.5,
          strokeDashArray: [6, 4],
          selectable:      false,
          evented:         false,
          name:            '__bleed__',
        })
      );

      // ── Safe zone guide — green dashed rectangle ────────────────────
      canvas.add(
        new fabric.Rect({
          left:            bleedPx + safePx,
          top:             bleedPx + safePx,
          width:           displayW - (bleedPx + safePx) * 2,
          height:          displayH - (bleedPx + safePx) * 2,
          fill:            'transparent',
          stroke:          '#22C55E',
          strokeWidth:     1,
          strokeDashArray: [4, 5],
          selectable:      false,
          evented:         false,
          name:            '__safe__',
        })
      );

      // ── B2B mode: prevent selection of brand-locked layers ──────────
      if (mode === 'b2b') {
        canvas.on('selection:created', (e: { selected?: { name?: string }[] }) => {
          const brandObjects = (e.selected ?? []).filter(
            (obj) => obj.name?.startsWith('__brand__')
          );
          if (brandObjects.length > 0) canvas.discardActiveObject();
        });
      }

      // ── Change listener — snapshot for undo history ─────────────────
      const snapshot = () => {
        const json = canvas.toJSON(['name']);
        const str  = JSON.stringify(json);
        setHistory((prev) => [...prev.slice(-19), str]);
        onUpdate?.(json);
      };

      canvas.on('object:added',    snapshot);
      canvas.on('object:modified', snapshot);
      canvas.on('object:removed',  snapshot);

      setFabricLoaded(true);

      onReady?.(
        () => canvas.toJSON(['name']),
        canvasRef.current
      );
    })();

    return () => {
      isMounted = false;
      fabricRef.current?.dispose();
      fabricRef.current = null;
    };
  // Re-init only when the product changes (guards against StrictMode double-mount)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [product.id]);

  // ── Toolbar: Add text ─────────────────────────────────────────────────
  const addText = useCallback(async () => {
    if (!fabricRef.current) return;
    const { fabric } = await import('fabric');
    const text = new fabric.IText('Your Text Here', {
      left:       bleedPx + safePx + 10,
      top:        bleedPx + safePx + 10,
      fontSize:   activeFontSize,
      fill:       activeColor,
      fontFamily: 'Inter, Helvetica, Arial, sans-serif',
    });
    fabricRef.current.add(text);
    fabricRef.current.setActiveObject(text);
    fabricRef.current.renderAll();
  }, [activeColor, activeFontSize, bleedPx, safePx]);

  // ── Toolbar: Upload image ─────────────────────────────────────────────
  const uploadImage = useCallback(() => fileInputRef.current?.click(), []);

  const handleFileChange = useCallback(
    async (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (!file || !fabricRef.current) return;

      const reader = new FileReader();
      reader.onload = async (ev) => {
        const src = ev.target?.result as string;
        const { fabric } = await import('fabric');

        fabric.Image.fromURL(src, (img) => {
          const maxW  = displayW - (bleedPx + safePx) * 2;
          const maxH  = displayH - (bleedPx + safePx) * 2;
          const scale = Math.min(maxW / (img.width ?? 1), maxH / (img.height ?? 1), 1);
          img.set({ left: bleedPx + safePx, top: bleedPx + safePx, scaleX: scale, scaleY: scale });
          fabricRef.current!.add(img);
          fabricRef.current!.setActiveObject(img);
          fabricRef.current!.renderAll();
        });
      };
      reader.readAsDataURL(file);
      e.target.value = ''; // allow re-upload of the same file
    },
    [bleedPx, safePx, displayW, displayH]
  );

  // ── Toolbar: Add shape ────────────────────────────────────────────────
  const addShape = useCallback(async () => {
    if (!fabricRef.current) return;
    const { fabric } = await import('fabric');
    fabricRef.current.add(
      new fabric.Rect({
        left:        bleedPx + safePx + 20,
        top:         bleedPx + safePx + 20,
        width:       80,
        height:      50,
        fill:        'transparent',
        stroke:      '#C9A84C',
        strokeWidth: 2,
        rx:          6,
        ry:          6,
      })
    );
  }, [bleedPx, safePx]);

  // ── Toolbar: Delete selected ──────────────────────────────────────────
  const deleteSelected = useCallback(() => {
    if (!fabricRef.current) return;
    const obj = fabricRef.current.getActiveObject();
    if (obj && !String(obj.name ?? '').startsWith('__')) {
      fabricRef.current.remove(obj);
    }
  }, []);

  // ── Toolbar: Undo ─────────────────────────────────────────────────────
  const undo = useCallback(() => {
    if (history.length < 2 || !fabricRef.current) return;
    const prev = history[history.length - 2];
    setHistory((h) => h.slice(0, -1));
    fabricRef.current.loadFromJSON(JSON.parse(prev), () => {
      fabricRef.current!.renderAll();
    });
  }, [history]);

  // ── Color change — also updates selected text object ─────────────────
  const handleColorChange = useCallback((color: string) => {
    setActiveColor(color);
    if (!fabricRef.current) return;
    const obj = fabricRef.current.getActiveObject();
    if (obj && ['i-text', 'textbox', 'text'].includes(obj.type)) {
      obj.set('fill', color);
      fabricRef.current.renderAll();
    }
  }, []);

  // ── Font size change — also updates selected text object ──────────────
  const handleFontSizeChange = useCallback((size: number) => {
    const clamped = Math.max(6, Math.min(200, size));
    setActiveFontSize(clamped);
    if (!fabricRef.current) return;
    const obj = fabricRef.current.getActiveObject();
    if (obj && ['i-text', 'textbox', 'text'].includes(obj.type)) {
      obj.set('fontSize', clamped);
      fabricRef.current.renderAll();
    }
  }, []);

  return (
    <div className="flex flex-col gap-4">

      {/* ── Toolbar ─────────────────────────────────────────────────── */}
      <div className="flex flex-wrap gap-2 items-center p-3 rounded-xl bg-white/3 border border-white/8">
        <button
          onClick={addText}
          disabled={!fabricLoaded}
          className="btn-secondary text-sm py-2 px-4 disabled:opacity-40"
          title="Add editable text layer"
        >
          + Text
        </button>
        <button
          onClick={uploadImage}
          disabled={!fabricLoaded}
          className="btn-secondary text-sm py-2 px-4 disabled:opacity-40"
          title="Upload an image from your device"
        >
          ↑ Image
        </button>
        <button
          onClick={addShape}
          disabled={!fabricLoaded}
          className="btn-secondary text-sm py-2 px-4 disabled:opacity-40"
          title="Add a decorative rectangle"
        >
          □ Shape
        </button>
        <button
          onClick={deleteSelected}
          disabled={!fabricLoaded}
          className="btn-secondary text-sm py-2 px-4 text-red-400 border-red-400/40 hover:bg-red-400/10 disabled:opacity-40"
          title="Delete the selected object"
        >
          ✕ Delete
        </button>
        <button
          onClick={undo}
          disabled={!fabricLoaded || history.length < 2}
          className="btn-secondary text-sm py-2 px-4 disabled:opacity-40"
          title="Undo the last action"
        >
          ↩ Undo
        </button>

        <div className="ml-auto flex items-center gap-3 flex-wrap">
          <div className="flex items-center gap-2">
            <label className="text-xs text-white/50">Color</label>
            <input
              type="color"
              value={activeColor}
              onChange={(e) => handleColorChange(e.target.value)}
              className="w-8 h-8 rounded cursor-pointer border border-white/20 bg-transparent"
              title="Text / fill color"
            />
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs text-white/50">Size</label>
            <input
              type="number"
              value={activeFontSize}
              min={6}
              max={200}
              onChange={(e) => handleFontSizeChange(Number(e.target.value))}
              className="w-16 input-field text-sm py-1.5 px-2"
              title="Font size (pt)"
            />
          </div>
        </div>
      </div>

      {/* ── Canvas wrapper ───────────────────────────────────────────── */}
      <div className="relative overflow-auto rounded-xl border border-white/10 bg-white/5 flex items-center justify-center p-4 min-h-[200px]">

        {/* Loading overlay */}
        {!fabricLoaded && (
          <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 z-10 bg-brand-navy/60 backdrop-blur-sm rounded-xl">
            <div className="w-10 h-10 border-2 border-brand-gold border-t-transparent rounded-full animate-spin" />
            <p className="text-white/50 text-sm">Initialising canvas…</p>
          </div>
        )}

        {/* Guide legend */}
        <div className="absolute top-3 right-3 flex flex-col gap-1 text-xs text-white/40 z-10 select-none">
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-6 border-t-2 border-dashed border-red-400/80" />
            Bleed ({product.bleed_mm}mm)
          </span>
          <span className="flex items-center gap-1.5">
            <span className="inline-block w-6 border-t border-dashed border-green-500/80" />
            Safe Zone ({product.safe_zone_mm ?? '3'}mm)
          </span>
        </div>

        <canvas ref={canvasRef} />
      </div>

      {/* B2B mode badge */}
      {mode === 'b2b' && (
        <p className="text-xs text-amber-400/70 text-center py-2 px-4 rounded-lg bg-amber-400/5 border border-amber-400/15">
          B2B Mode — brand template is locked. Contact your account manager to modify brand elements.
        </p>
      )}

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/png,image/jpeg,image/webp,image/svg+xml"
        className="hidden"
        onChange={handleFileChange}
      />
    </div>
  );
}
