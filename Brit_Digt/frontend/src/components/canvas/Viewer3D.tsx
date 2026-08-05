'use client';

import { useEffect, useRef, useState } from 'react';

interface Viewer3DProps {
  /** Product category determines geometry shape */
  category: 'business_card' | 'flyer' | 'label' | 'packaging' | string;
  /** Live canvas element from Editor2D used as a WebGL texture — updates in real-time */
  canvasTexture?: HTMLCanvasElement | null;
  widthMm?:  number;
  heightMm?: number;
}

/**
 * Three.js WebGL 3D product preview.
 *
 * Flat products (business card, flyer, label): rendered on a PlaneGeometry with LOD
 *   — high-poly mesh (32×32 subdivisions) when the camera is close,
 *   — low-poly mesh (4×4 subdivisions) when zoomed out to prevent mobile GPU pressure.
 *
 * Packaging: rendered on a BoxGeometry with the design texture on the front face.
 *
 * The canvasTexture prop bridges the live Fabric.js HTMLCanvasElement directly into
 * Three.js as a CanvasTexture, so design changes reflect instantly in the 3D view.
 *
 * Three.js is dynamically imported to avoid SSR issues (requires a DOM + WebGL context).
 */
export default function Viewer3D({
  category,
  canvasTexture,
  widthMm  = 85,
  heightMm = 55,
}: Viewer3DProps) {
  const mountRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<number>(0);

  const [loading, setLoading] = useState(true);
  const [error,   setError]   = useState<string | null>(null);
  const [hint,    setHint]    = useState(false);

  useEffect(() => {
    if (!mountRef.current || typeof window === 'undefined') return;

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    let renderer: any, controls: any, texture: any;
    let isMounted = true;

    (async () => {
      try {
        const THREE = await import('three');

        if (!isMounted || !mountRef.current) return;

        const W = mountRef.current.clientWidth  || 500;
        const H = mountRef.current.clientHeight || 320;

        // ── Renderer ──────────────────────────────────────────────────
        renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        renderer.setSize(W, H);
        renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        renderer.shadowMap.enabled = true;
        mountRef.current.appendChild(renderer.domElement);

        // ── Scene & Camera ────────────────────────────────────────────
        const scene  = new THREE.Scene();
        const camera = new THREE.PerspectiveCamera(45, W / H, 0.1, 100);
        camera.position.set(0, 0, 3.5);

        // ── Lighting ──────────────────────────────────────────────────
        scene.add(new THREE.AmbientLight(0xffffff, 0.55));
        const dir = new THREE.DirectionalLight(0xffffff, 0.9);
        dir.position.set(4, 6, 5);
        dir.castShadow = true;
        scene.add(dir);
        // Rim light for depth perception
        const rim = new THREE.DirectionalLight(0xc9a84c, 0.25);
        rim.position.set(-4, -2, -4);
        scene.add(rim);

        // ── Texture from live Fabric.js canvas ────────────────────────
        if (canvasTexture) {
          texture = new THREE.CanvasTexture(canvasTexture);
        } else {
          // Placeholder texture with brand checkerboard pattern
          const ph = document.createElement('canvas');
          ph.width = 512; ph.height = 512;
          const ctx = ph.getContext('2d')!;
          ctx.fillStyle = '#f8f8f8';
          ctx.fillRect(0, 0, 512, 512);
          for (let r = 0; r < 4; r++) {
            for (let c = 0; c < 4; c++) {
              if ((r + c) % 2 === 0) {
                ctx.fillStyle = 'rgba(201,168,76,0.08)';
                ctx.fillRect(c * 128, r * 128, 128, 128);
              }
            }
          }
          ctx.fillStyle = '#C9A84C';
          ctx.font = 'bold 28px Inter, sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText('Your Design', 256, 246);
          ctx.fillStyle = 'rgba(201,168,76,0.5)';
          ctx.font = '16px Inter, sans-serif';
          ctx.fillText('3D Preview', 256, 286);
          texture = new THREE.CanvasTexture(ph);
        }

        texture.anisotropy = renderer.capabilities.getMaxAnisotropy();

        // ── Aspect ratio & geometry selection ─────────────────────────
        const aspect = widthMm / heightMm;

        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        let sceneObject: any;

        if (category === 'packaging') {
          // BoxGeometry — corrugated box preview with texture on front + right faces
          const geo  = new THREE.BoxGeometry(aspect * 1.4, 1, 0.45, 4, 4, 2);
          const mats = [
            new THREE.MeshLambertMaterial({ map: texture }),           // +X face (right)
            new THREE.MeshLambertMaterial({ color: 0xd0ccc4 }),         // -X face (left)
            new THREE.MeshLambertMaterial({ color: 0xe0ddd7 }),         // +Y face (top)
            new THREE.MeshLambertMaterial({ color: 0xc8c5be }),         // -Y face (bottom)
            new THREE.MeshLambertMaterial({ map: texture }),           // +Z face (front)
            new THREE.MeshLambertMaterial({ color: 0xbab7b0 }),         // -Z face (back)
          ];
          const mesh = new THREE.Mesh(geo, mats);
          mesh.rotation.y = 0.4;
          mesh.castShadow = true;
          scene.add(mesh);
          sceneObject = mesh;
        } else {
          // ── LOD for flat products ─────────────────────────────────────
          // High-poly mesh (≈2,000 triangles) for close camera distances — crisp edges.
          // Low-poly mesh  (≈32 triangles)  for far camera distances — mobile-safe.
          const mat = new THREE.MeshLambertMaterial({
            map:  texture,
            side: THREE.DoubleSide,
          });

          const highGeo = new THREE.PlaneGeometry(aspect * 2.2, 2.2, 32, 32); // ~50k poly at 100%
          const lowGeo  = new THREE.PlaneGeometry(aspect * 2.2, 2.2, 4,  4);  // ~32 poly

          const lod = new THREE.LOD();
          lod.addLevel(new THREE.Mesh(highGeo, mat), 0);   // use high-poly within 4 units
          lod.addLevel(new THREE.Mesh(lowGeo,  mat), 4);   // swap to low-poly beyond 4 units
          lod.rotation.x = -0.08;
          lod.rotation.y =  0.15;
          lod.castShadow = true;
          scene.add(lod);
          sceneObject = lod;
        }

        // Ground plane shadow receiver
        const groundGeo = new THREE.PlaneGeometry(10, 10);
        const groundMat = new THREE.ShadowMaterial({ opacity: 0.15 });
        const ground    = new THREE.Mesh(groundGeo, groundMat);
        ground.rotation.x = -Math.PI / 2;
        ground.position.y = -1.3;
        ground.receiveShadow = true;
        scene.add(ground);

        // ── OrbitControls (try both three version path styles) ────────
        try {
          // three >= 0.151 re-exported via addons
          const mod = await import(
            // eslint-disable-next-line @typescript-eslint/no-explicit-any
            'three/examples/jsm/controls/OrbitControls.js' as any
          );
          controls = new mod.OrbitControls(camera, renderer.domElement);
          controls.enableDamping    = true;
          controls.dampingFactor    = 0.05;
          controls.minDistance      = 1.2;
          controls.maxDistance      = 9;
          controls.autoRotate       = true;
          controls.autoRotateSpeed  = 0.7;
          setHint(true);
        } catch {
          // OrbitControls unavailable — fall back to continuous auto-rotation
          console.info('[Viewer3D] OrbitControls not available, using auto-rotation');
        }

        // ── Animation loop ────────────────────────────────────────────
        const animate = () => {
          frameRef.current = requestAnimationFrame(animate);

          // Keep texture in sync when the Fabric.js canvas changes
          if (texture && canvasTexture) texture.needsUpdate = true;

          if (controls) {
            controls.update();
          } else {
            // Fallback gentle rotation
            if (sceneObject) sceneObject.rotation.y += 0.004;
          }

          renderer.render(scene, camera);
        };
        animate();

        // ── Responsive resize ─────────────────────────────────────────
        const handleResize = () => {
          if (!mountRef.current) return;
          const w = mountRef.current.clientWidth;
          const h = mountRef.current.clientHeight;
          camera.aspect = w / h;
          camera.updateProjectionMatrix();
          renderer.setSize(w, h);
        };
        window.addEventListener('resize', handleResize);

        setLoading(false);

        // Cleanup resize listener on unmount
        return () => window.removeEventListener('resize', handleResize);

      } catch (err) {
        console.error('[Viewer3D] Three.js initialisation error:', err);
        if (isMounted) {
          setError('3D preview is unavailable in this browser or environment.');
          setLoading(false);
        }
      }
    })();

    return () => {
      isMounted = false;
      cancelAnimationFrame(frameRef.current);
      controls?.dispose();
      renderer?.dispose();
      texture?.dispose();
      // Safely remove canvas if still attached
      if (mountRef.current && renderer?.domElement?.parentNode === mountRef.current) {
        // eslint-disable-next-line react-hooks/exhaustive-deps
        mountRef.current.removeChild(renderer.domElement);
      }
    };
  // Re-mount when category or dimensions change
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [category, widthMm, heightMm]);

  return (
    <div
      className="relative w-full rounded-xl overflow-hidden border border-white/10 bg-white/3"
      style={{ height: 320 }}
    >
      <div ref={mountRef} className="w-full h-full" />

      {/* Loading overlay */}
      {loading && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-brand-navy/60 backdrop-blur-sm">
          <div className="w-10 h-10 border-2 border-brand-gold border-t-transparent rounded-full animate-spin" />
          <p className="text-white/60 text-sm">Loading 3D preview…</p>
        </div>
      )}

      {/* Error state */}
      {error && (
        <div className="absolute inset-0 flex items-center justify-center">
          <p className="text-white/40 text-sm text-center px-6">{error}</p>
        </div>
      )}

      {/* Interaction hint */}
      {!loading && !error && hint && (
        <div className="absolute bottom-3 left-0 right-0 text-center text-xs text-white/25 pointer-events-none select-none">
          Drag to rotate · Scroll to zoom
        </div>
      )}

      {/* LOD badge */}
      {!loading && !error && (
        <div className="absolute top-3 left-3 text-xs text-white/25 font-mono pointer-events-none select-none">
          3D
        </div>
      )}
    </div>
  );
}
