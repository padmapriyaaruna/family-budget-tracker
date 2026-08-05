'use client';

import { useState, useEffect, useRef, useCallback } from 'react';
import { useParams, useRouter } from 'next/navigation';
import Link from 'next/link';
import dynamic from 'next/dynamic';
import { MOCK_PRODUCTS } from '@/lib/products';
import { Product, GeneratePdfPayload } from '@/types';
import { generatePdf } from '@/lib/api';
import { useAppDispatch } from '@/store/hooks';
import { setCanvasJson, setPdfResult } from '@/store/cartSlice';
import Editor2D from '@/components/canvas/Editor2D';

// Viewer3D uses Three.js / WebGL — dynamically imported to avoid SSR failures
const Viewer3D = dynamic(() => import('@/components/canvas/Viewer3D'), {
  ssr: false,
  loading: () => (
    <div className="w-full rounded-xl border border-white/10 bg-white/3 flex items-center justify-center" style={{ height: 320 }}>
      <p className="text-white/30 text-sm">Loading 3D preview…</p>
    </div>
  ),
});

const PX_PER_MM = 3.5;

interface GenerateResult {
  pdfUrl:   string;
  filename: string;
  message:  string;
}

export default function DesignStudioPage() {
  const params   = useParams<{ id: string }>();
  const router   = useRouter();
  const dispatch = useAppDispatch();

  // Refs that surface canvas state from Editor2D without causing re-renders
  const getCanvasJsonRef = useRef<(() => object) | null>(null);
  const canvasElRef      = useRef<HTMLCanvasElement | null>(null);

  const [product, setProduct]       = useState<Product | null>(null);
  const [loading, setLoading]       = useState(true);
  const [generating, setGenerating] = useState(false);
  const [result, setResult]         = useState<GenerateResult | null>(null);
  const [error, setError]           = useState<string | null>(null);
  const [show3D, setShow3D]         = useState(false);

  // ── Load product (sessionStorage → mock fallback) ─────────────────────
  useEffect(() => {
    const stored = sessionStorage.getItem('selectedProduct');
    if (stored) {
      setProduct(JSON.parse(stored) as Product);
      setLoading(false);
      return;
    }
    const mock = MOCK_PRODUCTS.find((p) => p.id === params.id);
    if (mock) setProduct(mock);
    setLoading(false);
  }, [params.id]);

  // ── Canvas change → Redux ─────────────────────────────────────────────
  const handleCanvasUpdate = useCallback(
    (json: object) => { dispatch(setCanvasJson(json)); },
    [dispatch]
  );

  // ── Canvas ready → capture getter + element refs ──────────────────────
  const handleCanvasReady = useCallback(
    (getJson: () => object, el: HTMLCanvasElement | null) => {
      getCanvasJsonRef.current = getJson;
      canvasElRef.current      = el;
    },
    []
  );

  // ── Generate print-ready PDF ──────────────────────────────────────────
  const handleGenerate = async () => {
    if (!product || !getCanvasJsonRef.current) return;
    setGenerating(true);
    setError(null);

    try {
      const canvasJson  = getCanvasJsonRef.current();
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const allObjects   = (canvasJson as any).objects ?? [];
      // Strip guide rectangles — they must not appear in the PDF
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const printObjects = allObjects.filter((obj: any) =>
        !String(obj.name ?? '').startsWith('__')
      );

      const widthMm  = parseFloat(product.width_mm);
      const heightMm = parseFloat(product.height_mm);
      const bleedMm  = parseFloat(product.bleed_mm);
      const canvasW  = Math.min(widthMm  * PX_PER_MM + bleedMm * PX_PER_MM * 2, 800);
      const canvasH  = Math.min(heightMm * PX_PER_MM + bleedMm * PX_PER_MM * 2, 500);

      const payload: GeneratePdfPayload = {
        productId:      product.id,
        productName:    product.name,
        widthMm,
        heightMm,
        bleedMm,
        canvasWidthPx:  canvasW,
        canvasHeightPx: canvasH,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        objects:        printObjects as any,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        background:     (canvasJson as any).background ?? '#ffffff',
      };

      const res = await generatePdf(payload);
      setResult(res);
      dispatch(setPdfResult({ pdfUrl: res.pdfUrl, filename: res.filename }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'PDF generation failed. Check the backend is running.');
    } finally {
      setGenerating(false);
    }
  };

  const handleProceedToCheckout = () => {
    if (!product) return;
    sessionStorage.setItem('selectedProduct', JSON.stringify(product));
    router.push('/checkout');
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <div className="w-12 h-12 border-2 border-brand-gold border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!product) {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center gap-4">
        <p className="text-white/60 text-xl">Product not found.</p>
        <Link href="/" className="btn-primary">← Back to Catalog</Link>
      </div>
    );
  }

  const is3DSupported = ['packaging', 'label', 'business_card', 'flyer'].includes(product.category);

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-10">
      {/* Breadcrumb */}
      <nav className="flex items-center gap-2 text-sm text-white/40 mb-8">
        <Link href="/" className="hover:text-white transition-colors">Products</Link>
        <span>/</span>
        <Link href={`/product/${product.id}`} className="hover:text-white transition-colors">{product.name}</Link>
        <span>/</span>
        <span className="text-brand-gold">Design Studio</span>
      </nav>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-8">
        {/* ── Canvas / 3D panel ─────────────────────────────────────── */}
        <div className="xl:col-span-2 space-y-4">
          <div className="glass-card p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-xl font-display font-bold text-white">Design Your {product.name}</h2>
              {is3DSupported && (
                <div className="flex gap-1 p-1 rounded-lg bg-white/5 border border-white/10">
                  <button onClick={() => setShow3D(false)} className={`px-3 py-1.5 rounded text-xs font-medium transition-all ${!show3D ? 'bg-brand-gold text-brand-navy' : 'text-white/50 hover:text-white'}`}>2D Editor</button>
                  <button onClick={() => setShow3D(true)}  className={`px-3 py-1.5 rounded text-xs font-medium transition-all ${ show3D ? 'bg-brand-gold text-brand-navy' : 'text-white/50 hover:text-white'}`}>3D Preview</button>
                </div>
              )}
            </div>
            {!show3D && <Editor2D product={product} onUpdate={handleCanvasUpdate} onReady={handleCanvasReady} />}
            {show3D  && <Viewer3D category={product.category} canvasTexture={canvasElRef.current} widthMm={parseFloat(product.width_mm)} heightMm={parseFloat(product.height_mm)} />}
          </div>
        </div>

        {/* ── Sidebar ─────────────────────────────────────────────────── */}
        <div className="flex flex-col gap-4">
          {/* Specs */}
          <div className="glass-card p-5">
            <h3 className="text-xs font-semibold text-white/50 uppercase tracking-widest mb-4">Product Specs</h3>
            <div className="space-y-2.5 text-sm">
              {[{l:'Size',v:`${product.width_mm} × ${product.height_mm} mm`},{l:'Bleed',v:`${product.bleed_mm} mm`},{l:'Finish',v:product.paper_finish.replace('_',' ')},{l:'Weight',v:`${product.paper_gsm} gsm`}].map(({l,v})=>(
                <div key={l} className="flex justify-between"><span className="text-white/40">{l}</span><span className="text-white capitalize">{v}</span></div>
              ))}
            </div>
          </div>

          {/* Generate PDF */}
          <div className="glass-card p-5">
            <h3 className="text-xs font-semibold text-white/50 uppercase tracking-widest mb-2">Print-Ready PDF</h3>
            <p className="text-xs text-white/40 mb-4 leading-relaxed">Generates a CMYK PDF with {product.bleed_mm}mm bleed and safe-zone guides.</p>
            <button onClick={handleGenerate} disabled={generating} className="btn-primary w-full text-sm py-3 disabled:opacity-60">
              {generating ? <span className="flex items-center justify-center gap-2"><span className="w-4 h-4 border-2 border-brand-navy border-t-transparent rounded-full animate-spin"/>Generating…</span> : '🖨️ Generate Print PDF'}
            </button>
            {error && <p className="text-red-400 text-xs mt-3 leading-relaxed">{error}</p>}
          </div>

          {/* Result */}
          {result && (
            <div className="glass-card p-5 border border-emerald-500/25">
              <div className="flex items-center gap-2 mb-2"><span className="text-emerald-400 text-lg">✓</span><h3 className="text-sm font-semibold text-white">PDF Ready</h3></div>
              <p className="text-xs text-white/40 mb-4">{result.message}</p>
              <a href={result.pdfUrl} download={result.filename} className="btn-secondary w-full text-sm py-2.5 text-center block mb-3">↓ Download PDF</a>
              <button onClick={handleProceedToCheckout} className="btn-primary w-full text-sm py-2.5">Proceed to Checkout →</button>
            </div>
          )}

          {/* Tips */}
          <div className="glass-card p-5 text-xs text-white/35 space-y-2">
            <p className="font-semibold text-white/50 mb-2">Tips</p>
            <p>Keep important content inside the green safe zone.</p>
            <p>Extend backgrounds to the red bleed edge to avoid white borders.</p>
            <p>Use minimum 300 DPI images for sharp print results.</p>
          </div>
        </div>
      </div>
    </div>
  );
}


