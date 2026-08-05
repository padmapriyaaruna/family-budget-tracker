# Britannia Digi Print — Complete Project Build Prompt

Use this document to rebuild the entire Britannia Digi Print web-to-print platform from scratch. Read every section carefully before writing a single line of code.

---

## What This Project Is

Build a full-stack, production-grade **web-to-print e-commerce platform** called **Britannia Digi Print**. It is a web application where customers can browse print products (business cards, flyers, labels), design them using an online canvas tool, and place orders with payment. The backend generates professional, print-ready PDF files from the customer's designs.

The platform is intended for the Indian market, dispatching from Mumbai, serving customers across all Indian PIN codes.

---

## Technology Stack

### Backend
- Runtime: Node.js with TypeScript
- Framework: Express.js
- Databases (Hybrid Approach):
  - **PostgreSQL** on Neon DB (serverless cloud Postgres) — for structured relational data: users, products, orders, pricing
  - **MongoDB Atlas** (free tier) — for unstructured, deeply nested canvas design JSON payloads, linked to PostgreSQL order UUIDs. Keeps relational tables clean. Falls back gracefully to the PostgreSQL `canvas_json` column if MongoDB is unavailable.
- PDF generation: PDFKit library
- PDF preflighting: Ghostscript CLI (optional — service degrades gracefully if not installed)
- ORM / DB access: Raw SQL using the `pg` library for PostgreSQL; Mongoose ODM for MongoDB
- Authentication: JSON Web Tokens (JWT) with role-based access control (RBAC) supporting three roles: `b2c` (retail customer), `b2b` (trade account), and `admin`
- Unique ID generation: `uuid` library (v4 UUIDs everywhere)

### Frontend
- Framework: Next.js 14 with the App Router
- Language: TypeScript
- State management: Redux Toolkit with a typed cart slice, wrapped in a client-side `StoreProvider`
- Styling: Tailwind CSS with a fully custom design system
- 2D Design Canvas: Fabric.js version 5 — dynamically imported to avoid SSR failures. Supports `b2c` (fully unlocked free-form) and `b2b` (brand-locked template) modes
- 3D Visualization: Three.js with WebGL for realistic product previews. Uses Level of Detail (LOD) — high-poly mesh when camera is close, low-poly when zoomed out to prevent mobile GPU crashes. The live Fabric.js canvas element is bridged directly as a WebGL CanvasTexture so design changes reflect in 3D instantly
- HTTP client: Axios and native fetch
- Fonts: Inter (body) and Playfair Display (headings), loaded from Google Fonts
- Payment: Razorpay (loaded via CDN script tag, not npm)
- Logistics: TrackCourier.io free-tier API for shipment tracking; Delhivery for AWB generation (mock implementation with TODO for real integration)

### Infrastructure and Deployment
- Containerisation: Docker with multi-stage builds for both backend and frontend
- Local orchestration: Docker Compose
- Cloud deployment: Render.com (both services on the free plan)
- Database: Neon DB (PostgreSQL, serverless) + MongoDB Atlas (free tier)
- Environment variables: managed through `.env` files locally and Render's dashboard in production

---

## Project Folder Structure

The entire project lives inside a single root folder. The root contains two main sub-folders — `backend` and `frontend` — plus the shared infrastructure files. Do not place any code at the root level except for Docker and deployment config.

```
/                        ← project root
├── docker-compose.yml
├── render.yaml
├── backend/
│   ├── Dockerfile
│   ├── package.json
│   ├── tsconfig.json
│   └── src/
│       ├── index.ts
│       ├── controllers/
│       │   ├── orderController.ts
│       │   ├── pdfController.ts
│       │   └── productController.ts
│       ├── db/
│       │   ├── connection.ts       ← PostgreSQL pool
│       │   ├── mongo.ts            ← MongoDB Atlas connection + CanvasDesign model
│       │   ├── migrate.ts
│       │   └── schema.sql
│       ├── middleware/
│       │   └── auth.ts             ← JWT authentication + RBAC middleware
│       ├── routes/
│       │   ├── index.ts
│       │   └── logistics.ts        ← AWB generation, tracking proxy, webhook listener
│       └── services/
│           ├── pdfService.ts
│           └── preflightService.ts ← Ghostscript-based PDF preflight
└── frontend/
    ├── Dockerfile
    ├── next.config.js
    ├── next-env.d.ts
    ├── package.json
    ├── postcss.config.js
    ├── tailwind.config.ts
    ├── tsconfig.json
    ├── vercel.json
    ├── public/          ← empty folder, must exist
    └── src/
        ├── app/
        │   ├── globals.css
        │   ├── layout.tsx           ← wrapped in Redux StoreProvider
        │   ├── page.tsx
        │   ├── checkout/
        │   │   └── page.tsx         ← PIN code auto-fill, Redux clearCart on success
        │   ├── design-studio/
        │   │   └── [id]/
        │   │       └── page.tsx     ← uses Editor2D + Viewer3D, dispatches to Redux
        │   └── product/
        │       └── [id]/
        │           └── page.tsx
        ├── components/
        │   ├── canvas/
        │   │   ├── Editor2D.tsx     ← Fabric.js canvas component (b2c/b2b modes)
        │   │   └── Viewer3D.tsx     ← Three.js WebGL 3D preview with LOD
        │   ├── Navbar.tsx
        │   ├── PricingTable.tsx
        │   └── ProductCard.tsx
        ├── store/
        │   ├── index.ts             ← Redux configureStore
        │   ├── cartSlice.ts         ← cart state: item, canvasJson, pdfUrl
        │   ├── hooks.ts             ← typed useAppDispatch / useAppSelector
        │   └── StoreProvider.tsx    ← client-side Redux Provider wrapper
        ├── lib/
        │   ├── api.ts
        │   └── products.ts
        └── types/
            └── index.ts
```

---

## Backend — Detailed Specification

### Package Configuration (backend/package.json)
- Project name: `britannia-digi-print-backend`
- Scripts: `dev` (ts-node-dev with respawn and transpile-only), `build` (tsc), `start` (node dist/index.js), `migrate` (ts-node migration)
- Runtime dependencies: `express`, `cors`, `dotenv`, `pg`, `pdfkit`, `uuid`, `mongoose`, `jsonwebtoken`
- Dev dependencies: TypeScript, ts-node, ts-node-dev, `@types` for all runtime deps including `@types/jsonwebtoken`

### TypeScript Config (backend/tsconfig.json)
- Target: ES2020, module: CommonJS
- `outDir` is `./dist`, `rootDir` is `./src`
- Enable `esModuleInterop`, `strict`, `skipLibCheck`, `resolveJsonModule`

### Database Connection (backend/src/db/connection.ts)
- Use the `pg` Pool class connected to Neon DB via `DATABASE_URL`
- Throw an error at startup if `DATABASE_URL` is not set
- Enable SSL with `rejectUnauthorized: true`
- Pool: max 10 connections, idle timeout 30s, connection timeout 10s
- Export a named `query` helper that logs the first 80 chars of SQL, duration, and row count

### MongoDB Connection (backend/src/db/mongo.ts)
- Read `MONGODB_URI` from the environment. If not set, log a warning and skip — the system continues using the PostgreSQL `canvas_json` column as a fallback
- Define a Mongoose schema called `canvas_designs` with fields: `orderId` (String, indexed), `productId` (String), `canvasJson` (Mixed), `version` (Number, default 1), plus timestamps
- Export `connectMongo()` — call this after the Express server starts. It is non-fatal: if Atlas is unreachable, log the error and continue
- Export `saveCanvasDesign(orderId, productId, canvasJson)` — upserts by orderId, returns the MongoDB `_id` string or null if Mongo is unavailable
- Export `getCanvasDesign(orderId)` — returns the `canvasJson` object or null. When casting the `lean()` result to a typed shape, always cast through `unknown` first (e.g. `(doc as unknown as { canvasJson: object })`) to satisfy TypeScript's strict overlap check

### JWT Authentication Middleware (backend/src/middleware/auth.ts)
- Read `JWT_SECRET` from the environment. If not set, warn loudly and use a dev fallback — never let this reach production without being set
- Define a `UserRole` type union: `'b2c' | 'b2b' | 'admin'`
- Define a `JwtPayload` interface with `userId`, `email`, and `role`
- Augment the Express `Request` type globally to add an optional `user: JwtPayload` field
- Export `authenticate` middleware: extracts the Bearer token from the `Authorization` header, verifies it, and attaches the decoded payload to `req.user`. Returns 401 if the header is missing or the token is invalid
- Export `requireRole(...roles)` middleware factory: checks `req.user.role` against the allowed roles. Returns 401 if unauthenticated, 403 if the role is not in the allowed list
- Export `signToken(payload)` helper: signs a JWT with 7-day expiry — use this in login/OAuth callback controllers
- Export `decodeToken(token)` helper: decodes without throwing, returns null on failure — use this for optional auth

### Preflight Service (backend/src/services/preflightService.ts)
This service validates generated PDFs before they go to press. It is designed to degrade gracefully — if Ghostscript is not installed, it returns a warning instead of throwing.

Export `preflightPdf(pdfPath, options)` — an async function that:
- Checks the file exists first; if not, returns a failed result with an error
- Runs Ghostscript with the `nullpage` device (parses the PDF without rendering anything, zero output files). The command is `gs -dNODISPLAY -dNOPAUSE -dBATCH -dQUIET -sDEVICE=nullpage <filepath>`
- Scans the combined stdout+stderr output for known warning patterns: the word "error" (structural PDF issue), "devicergb" (RGB assets in a CMYK workflow), "lowres" or "resolution below" (raster images under the minimum DPI threshold), and "font not found" (unembedded fonts)
- Each pattern found adds a human-readable warning message to the result
- If Ghostscript is not installed (ENOENT error), adds an informational warning explaining how to install it
- Only marks `passed: false` on hard errors (file not found, or explicit structural parse errors); warnings still pass so the workflow is not blocked
- Returns a `PreflightResult` object with: `passed`, `warnings`, `errors`, and an `info` block containing estimated page count, color spaces, whether bleed is present, estimated DPI, and whether Ghostscript was found

Export `quickPreflight(pdfPath)` — a synchronous check that validates the file has a `.pdf` extension, exists on disk, is at least 100 bytes in size, and is under 500 MB. Use this as a fast guard at upload time before spawning Ghostscript.

### Logistics Routes (backend/src/routes/logistics.ts)
Mount this router at `/api/logistics` in the main routes file.

**POST /api/logistics/webhook**: Receives push events from Delhivery or TrackCourier.io. Accepts `awb` and `status` in the request body. Maps courier status strings (like `in_transit`, `out_for_delivery`, `delivered`, `rto_initiated`) to the internal `order_status` enum. Finds the matching order by searching the `notes` column for the pattern `AWB:<number>` using a case-insensitive LIKE query. Updates the order status. If the courier status is not in the mapping, acknowledges the webhook without updating the database (idempotent). Register this URL in your courier dashboard as the webhook endpoint.

**GET /api/logistics/track/:awb**: Proxies a tracking request to the TrackCourier.io API. Reads `TRACKCOURIER_API_KEY` from the environment and passes it as a header. Validates the AWB format before making the external request. Sets an 8-second abort timeout. Returns the API response directly.

**POST /api/logistics/awb**: Generates an Air Waybill for a confirmed order. Looks up the order by ID and checks it is in `payment_confirmed` state. Generates a mock AWB string (`BDP<timestamp>`) and stores it in the order's notes field as `AWB:<number>`, then advances the status to `dispatched`. Includes a clear TODO comment for replacing the mock with a real Delhivery API call.

### Database Schema (backend/src/db/schema.sql)
This is a PostgreSQL schema. The migration script reads this file and executes it all at once. Use `IF NOT EXISTS` on all create statements so it is safe to re-run.

Enable the `uuid-ossp` and `pgcrypto` extensions.

Create three PostgreSQL ENUM types:
1. `product_category` — values: business_card, flyer, label, poster, brochure, packaging, apparel (packaging and apparel added in Phase 2)
2. `order_status` — values: pending, payment_confirmed, in_production, dispatched, delivered, cancelled
3. `paper_finish` — values: matte, gloss, soft_touch, uncoated

Create four core tables:

**users table**: UUID primary key, name (VARCHAR 255), email (VARCHAR 320, unique), password_hash (TEXT), phone (VARCHAR 15), address (TEXT — not VARCHAR, for long Indian landmark addresses), city (VARCHAR 100), state (VARCHAR 100), pincode (VARCHAR 10), gstin (VARCHAR 15 for B2B), role (VARCHAR 20, default `b2c` — for JWT RBAC), created_at and updated_at. Index on email and role columns.

**products table**: UUID primary key, name (VARCHAR 255), category (enum), description (TEXT), base_price (NUMERIC 10,2), width_mm and height_mm (NUMERIC 8,2), bleed_mm (default 3.0), safe_zone_mm (default 3.0), paper_finish (enum, default matte), paper_gsm (INTEGER, default 350), min_quantity (default 50), print_sides (VARCHAR 10, default `4/0` — e.g. single-sided CMYK), finishing_technique (VARCHAR 100 — e.g. soft_touch_laminate, uv_spot, emboss), turnaround_days (INTEGER, default 2), thumbnail_url (TEXT), is_active (BOOLEAN), created_at.

Seed the products table with six products using `ON CONFLICT DO NOTHING`: Standard Business Card (85×55mm matte 350gsm ₹299), Gloss Business Card (85×55mm gloss 350gsm ₹349), A5 Flyer (148×210mm gloss 130gsm ₹599), A4 Flyer (210×297mm gloss 130gsm ₹899), Round Label 50mm (50×50mm gloss 90gsm ₹199), Rectangle Label 90×55mm (90×55mm matte 90gsm ₹249).

**orders table**: UUID primary key, user_id (FK to users, nullable), product_id (FK to products), quantity (positive integer), unit_price and total_price (NUMERIC 10,2), shipping_address (TEXT), billing_address (TEXT), customer_name, customer_email, customer_phone, canvas_json (JSONB — fallback storage when MongoDB is unavailable), pdf_path, pdf_url, razorpay_order_id, razorpay_payment_id, status (enum, default pending), mongo_canvas_id (TEXT — stores the MongoDB Atlas `_id` of the canvas design document when Mongo is available), notes (TEXT for special instructions and AWB storage), created_at, updated_at. Indexes on user_id, status, and created_at descending.

**pricing_tiers table**: UUID primary key, product_id (FK with CASCADE delete), quantity (INTEGER), unit_price (NUMERIC 10,2), total_price (generated stored column = quantity × unit_price). Unique constraint on (product_id, quantity).

Seed pricing tiers: Business cards at 100/250/500/1000 pcs. Flyers at 50/100/250/500 pcs. Labels at 250/500/1000/2500 pcs.

Create an `update_updated_at_column` trigger function and apply it as a BEFORE UPDATE trigger on users and orders tables.

The `packaging` and `apparel` ENUM values are added using `ALTER TYPE ... ADD VALUE IF NOT EXISTS` inside a `DO $$ BEGIN ... EXCEPTION WHEN duplicate_object THEN NULL; END $$` block so the migration is safe to re-run.

### Migration Script (backend/src/db/migrate.ts)
Read schema.sql from the same directory, connect a pool client, execute all SQL in one query, log success, release the client and end the pool. Exit with code 1 on failure.

### Main Server Entry (backend/src/index.ts)
- Load dotenv, read PORT (default 5000)
- CORS: in development allow any localhost port via regex; in production restrict to the `FRONTEND_URL` env var
- JSON body limit: 50mb (for base64 image payloads from the design studio)
- Request logger middleware
- Add a root GET `/` route that returns a JSON response with `{ service, status: "online", version, docs }` — this prevents the backend URL from returning a 404 when visited directly in a browser
- Mount all API routes under `/api`
- 404 handler returning `{ success: false, error: 'Route not found' }`
- Global error handler returning 500
- Listen on `0.0.0.0` so Docker can reach it
- After the server starts listening, call `connectMongo()` — this is non-blocking and non-fatal

### API Routes (backend/src/routes/index.ts)
All routes are under `/api`. The routes file also imports and mounts the logistics router and the preflight endpoint.

- `GET /health` — returns `{ status: 'ok', service, timestamp }`
- `GET /products` — list all active products with pricing tiers
- `GET /products/:id` — single product; validates UUID format first
- `POST /orders` — create order
- `GET /orders/:id` — get order
- `PATCH /orders/:id/status` — update order status
- `POST /generate-pdf` — generate print-ready PDF
- `GET /pdfs/:filename` — serve PDF file download; sanitize filename with `path.basename` to prevent path traversal
- `POST /preflight` — run Ghostscript preflight on a PDF path; calls `quickPreflight` first, then `preflightPdf`
- `use /logistics` — mount the logistics router

### Product Controller (backend/src/controllers/productController.ts)
**listProducts**: LEFT JOIN products with pricing_tiers, aggregate tiers with `json_agg` and `FILTER (WHERE pt.id IS NOT NULL)`, order by quantity, `COALESCE` to empty array. Return `{ success: true, data: rows }`.

**getProduct**: Same query but filtered by ID. Validate UUID regex before querying — return 404 immediately for non-UUID IDs like mock product IDs.

### Order Controller (backend/src/controllers/orderController.ts)
**createOrder**: Accept productId, quantity, customerName, customerEmail, optional customerPhone, shippingAddress, billingAddress, optional canvasJson, optional razorpayOrderId, optional notes. Validate required fields. Join product with matching pricing tier; fall back to base_price if no exact tier match. Generate UUID, insert to orders. Return 201 with orderId, totalPrice, unitPrice, status.

**getOrder**: Join with products table to return product_name, category, width_mm, height_mm. Return 404 if not found.

**updateOrderStatus**: Accept status and optional razorpayPaymentId. Use `COALESCE` so existing payment ID is preserved if not provided.

### PDF Controller (backend/src/controllers/pdfController.ts)
Accept productId, optional widthMm/heightMm/bleedMm, canvasWidthPx, canvasHeightPx, objects array. If dimensions are missing and productId is a valid UUID, look them up from the database. Apply safe defaults. Call `generatePrintPdf` service. Return `{ success: true, data: { pdfUrl, filename, message } }`.

### PDF Service (backend/src/services/pdfService.ts)
Defines interfaces for three canvas object types: text (textbox/i-text/text), image, and rect. Defines exported `CanvasPayload` and `PdfResult` interfaces.

Helper functions: `mmToPt(mm)` multiplies by 2.8346. `hexToRgb(hex)` parses hex to normalized 0–1 RGB. `canvasToPdfCoords(...)` maps canvas pixels proportionally to PDF points.

`generatePrintPdf` is async and returns a Promise. It creates a PDFDocument sized to product dimensions plus bleed on all four sides, fills the background, renders all canvas objects (rect fills, text with scaled font size, images decoded from base64), then draws red dashed bleed guides and green dashed safe zone guides. Resolves when the write stream finishes.

---

## Backend Docker Setup

### backend/Dockerfile
Multi-stage build. Builder stage: copy package files, `npm ci`, copy source, `npm run build`. Runner stage: create non-root user `expressjs` (uid 1001), install production deps only, copy compiled `dist`, create `/tmp/prints` with correct ownership, expose 5000, healthcheck on `/api/health`.

---

## Frontend — Detailed Specification

### Package Configuration (frontend/package.json)
- Dependencies: `next` 14.2.5, `react` v18, `react-dom` v18, `@reduxjs/toolkit`, `react-redux`, `fabric` v5, `three` (Three.js), `axios`
- Dev dependencies: TypeScript, all `@types` packages including `@types/three`, tailwindcss, eslint, autoprefixer, postcss

### Next.js Config (frontend/next.config.js)
- React strict mode, standalone output
- Allowed image domains: localhost:5000, `*.neon.tech`
- URL rewrite: `/api/:path*` proxies to the backend URL from `NEXT_PUBLIC_API_URL`
- Webpack: mark `canvas` as an external to prevent Fabric.js and Three.js from failing during server-side rendering

### Tailwind Config (frontend/tailwind.config.ts)
Custom brand color namespace (navy, gold, cream etc.), custom font families (Inter, Playfair Display, JetBrains Mono), custom gradients, shadows, and animations (fade-up, fade-in, shimmer, pulse-gold with corresponding keyframes).

### Global CSS (frontend/src/app/globals.css)
Google Fonts import, Tailwind layers, CSS custom properties for brand colors. Body uses navy gradient background. Custom scrollbar. Component classes: `.text-gold-gradient`, `.glass-card`, `.gold-divider`, `.btn-primary`, `.btn-secondary`, `.input-field`, `.section-heading`. Animation delay utilities.

### Redux Store (frontend/src/store/)
The store manages cart state across the entire app.

**cartSlice.ts**: Defines a `CartState` with: `item` (containing the selected Product and PricingTier), `canvasJson` (the serialised Fabric.js canvas state), `pdfUrl`, and `pdfFilename`. Reducers: `setCartItem`, `updateTier`, `setCanvasJson`, `setPdfResult`, and `clearCart` (called after successful Razorpay payment to reset state).

**index.ts**: Creates the Redux store with `configureStore`, exporting `RootState` and `AppDispatch` types.

**hooks.ts**: Exports typed `useAppDispatch` and `useAppSelector` hooks — always use these instead of the plain Redux hooks throughout the app.

**StoreProvider.tsx**: A client component (`'use client'`) that wraps children in the Redux `Provider`. Import this in the root layout so the entire app has access to the store.

### TypeScript Types (frontend/src/types/index.ts)
`PricingTier`, `Product`, `Order`, `CreateOrderPayload`, `GeneratePdfPayload`, `CanvasObject`, `CanvasObjectType`. Also declares the Razorpay global on `window` with a `RazorpayOptions` interface.

### API Client (frontend/src/lib/api.ts)
Reads `NEXT_PUBLIC_API_URL` and appends `/api`, or falls back to `/api`. Private `apiFetch` generic helper. Exports `fetchProducts`, `fetchProduct`, `createOrder`, `generatePdf`.

### Static Product Catalog (frontend/src/lib/products.ts)
`MOCK_PRODUCTS` array as offline fallback matching the six seeded DB products. Also exports `CATEGORY_LABELS` and `FINISH_LABELS` record maps.

---

## Frontend Pages

### Root Layout (frontend/src/app/layout.tsx)
Sets global metadata (title template, description, keywords, OpenGraph). Wraps everything in `StoreProvider` so Redux is available throughout the app. Renders Navbar, main content, and footer.

### Home Page (frontend/src/app/page.tsx)
Hero section, product catalog (from MOCK_PRODUCTS), features section. The layout and content are unchanged from Phase 1.

### Product Detail Page (frontend/src/app/product/[id]/page.tsx)
Unchanged from Phase 1. Fetches from API, falls back to mocks. Two-column layout with product visual and pricing table. "Design Now" and "Add to Cart" buttons store selections in sessionStorage and navigate to the appropriate page.

### Design Studio Page (frontend/src/app/design-studio/[id]/page.tsx)
A client component that uses the new `Editor2D` and `Viewer3D` components.

**Product loading**: Checks sessionStorage first, then falls back to mock products.

**Canvas state**: Instead of managing the Fabric.js canvas directly in the page, the page now holds two refs — `getCanvasJsonRef` (a function ref that calls `canvas.toJSON()`) and `canvasElRef` (a ref to the raw HTMLCanvasElement). These are populated by the `onReady` callback from `Editor2D`.

**Redux integration**: `handleCanvasUpdate` dispatches `setCanvasJson` to the Redux store whenever the canvas changes. `handleGenerate` calls the PDF API, then dispatches `setPdfResult`.

**2D / 3D toggle**: A toggle button switches between the `Editor2D` canvas and the `Viewer3D` preview. The toggle is only shown for products in categories that support 3D (packaging, label, business_card, flyer).

**3D texture bridge**: When Viewer3D is shown, `canvasElRef.current` (the live HTMLCanvasElement from Fabric.js) is passed directly to Viewer3D as the `canvasTexture` prop. Three.js creates a `CanvasTexture` from it and sets `needsUpdate = true` every animation frame, so design changes appear on the 3D model in real time.

**Sidebar**: Shows product specs, a generate PDF button with loading state, and on success shows a download link and a "Proceed to Checkout" button.

### Checkout Page (frontend/src/app/checkout/page.tsx)
A three-step client component (details → payment → success). Uses Redux `useAppDispatch` to call `clearCart` after successful payment.

**PIN code auto-fill**: The form has a dedicated PIN code input field. Whenever the user types a 6-digit number, a `fetchPinDetails` function fires automatically. It calls `https://api.postalpincode.in/pincode/<pin>` (a free public API, no key required). On success it extracts the `District` as city and `State` as state and fills those fields automatically. While the lookup is in progress a small spinner shows inside the PIN input. Both fields remain editable manually if the auto-fill result is wrong.

**Redux clearCart**: In the Razorpay payment handler, after the payment succeeds and the success step is shown, `dispatch(clearCart())` is called to reset the Redux cart state.

---

## Frontend Canvas Components

### Editor2D (frontend/src/components/canvas/Editor2D.tsx)
A reusable Fabric.js canvas component that encapsulates all canvas logic.

**Props**: `product` (determines dimensions), `mode` (`'b2c'` or `'b2b'`), `onUpdate` (called with the canvas JSON on every change), `onReady` (called once when Fabric is ready, provides a `getJson` getter function and the raw HTMLCanvasElement).

**Initialisation**: Dynamically imports Fabric.js on the client only. Calculates canvas display dimensions from product mm values × 3.5 px/mm, capped at 800×500. Creates bleed guide (red dashed, named `__bleed__`) and safe zone guide (green dashed, named `__safe__`) as non-selectable, non-evented rect objects. Calls `onReady` with the getter and canvas element when done.

**B2B mode**: Registers a `selection:created` listener that discards any selection of objects whose names start with `__brand__`, locking brand template elements.

**Undo history**: Listens to `object:added`, `object:modified`, `object:removed` and keeps a rolling 20-entry history stack.

**Toolbar actions**:
- Add Text: creates an `IText` object positioned inside the safe zone at the current active color and font size
- Upload Image: reads file as a data URL, creates a Fabric Image, scales it to fit within the printable area, centres it
- Add Shape: adds a rounded `Rect` with gold stroke and transparent fill
- Delete Selected: removes the active object, but never removes guide objects (names starting with `__`)
- Undo: pops the last history entry and loads the previous state
- Color picker: changes the active color AND updates the selected text object's fill immediately
- Font size number input: changes the active size AND updates the selected text object's fontSize immediately

**B2B mode badge**: Shows an amber banner below the canvas when mode is `'b2b'` explaining that brand elements are locked.

### Viewer3D (frontend/src/components/canvas/Viewer3D.tsx)
A Three.js WebGL component that shows a realistic 3D preview of the print product.

**Props**: `category` (determines geometry), `canvasTexture` (optional HTMLCanvasElement from Editor2D used as a live texture), `widthMm`, `heightMm`.

**Initialisation**: Dynamically imports Three.js on the client only. Creates a WebGLRenderer with antialiasing and alpha. Sets up a PerspectiveCamera at (0, 0, 3.5). Adds ambient light, a directional key light with shadows, and a rim light in brand gold to give depth.

**Texture**: If `canvasTexture` is provided, creates a `CanvasTexture` from it. Otherwise generates a placeholder canvas with a brand gold checkerboard pattern and "Your Design / 3D Preview" text. Sets `anisotropy` to the maximum supported value for sharper rendering.

**Geometry and LOD**: For `packaging` category, creates a `BoxGeometry` with the design texture mapped to the front and right faces. For all other categories, creates a `LOD` (Level of Detail) object: a high-poly `PlaneGeometry` (32×32 subdivisions, approximately 2,048 triangles) for distances under 4 units, and a low-poly version (4×4 subdivisions, approximately 32 triangles) for distances beyond 4 units. This prevents mobile GPU crashes when zoomed out.

**OrbitControls**: Dynamically imports `OrbitControls` from Three.js examples. Enables damping, sets min/max distance, and turns on auto-rotation at 0.7 speed. If OrbitControls fail to import (version mismatch), falls back to a simple auto-rotation in the animation loop.

**Animation loop**: Calls `requestAnimationFrame` recursively. On each frame, sets `texture.needsUpdate = true` when a live canvas texture is present, calls `controls.update()` if controls are loaded, and renders the scene.

**Responsive resize**: Registers a `window.resize` listener that updates the camera aspect ratio and renderer size.

**Cleanup**: On unmount, cancels the animation frame, disposes the renderer, controls, and texture, and removes the canvas DOM element safely.

**States**: Loading overlay (spinning gold circle) while Three.js initialises. Error state if WebGL is unavailable. Interaction hint ("Drag to rotate · Scroll to zoom") when OrbitControls are active. A small "3D" badge in the top-left corner.

---

## Frontend Docker Setup

### frontend/Dockerfile
Three-stage build. Stage 1 (deps): `npm ci`. Stage 2 (builder): copy everything, disable Next.js telemetry, ensure `public/` exists, `npm run build`. Stage 3 (runner): create non-root user `nextjs` (uid 1001), copy standalone build and static assets, expose 3000, set PORT and HOSTNAME, healthcheck.

---

## Infrastructure Files

### docker-compose.yml
Two services plus a named `pdf_output` volume.

**backend**: Builds from `./backend`. Environment variables: NODE_ENV, PORT=5000, DATABASE_URL, MONGODB_URI (from `.env`), JWT_SECRET (from `.env`), FRONTEND_URL=http://localhost:3000, PDF_OUTPUT_DIR=/tmp/prints, TRACKCOURIER_API_KEY (from `.env`, optional). Mounts `pdf_output` volume. Healthcheck on `/api/health`.

**frontend**: Builds from `./frontend`. Environment variables: NODE_ENV, NEXT_PUBLIC_API_URL=http://backend:5000, NEXT_PUBLIC_RAZORPAY_KEY. Depends on backend being healthy.

### render.yaml
Two web services on Render free plan.

**Backend** (`brit-digi-1britannia-digi-print-backend`): runtime node, buildCommand `npm install && npm run build`, startCommand `node dist/index.js`. Env vars: NODE_ENV, PORT=5000, DATABASE_URL (`sync: false` — set manually), MONGODB_URI (`sync: false`), JWT_SECRET (`sync: false`), PDF_OUTPUT_DIR=/tmp/prints, FRONTEND_URL (hardcoded to the frontend Render URL), TRACKCOURIER_API_KEY (`sync: false`).

**Frontend** (`brit-digi-frontend`): runtime node, buildCommand `npm install && npm run build`, startCommand `node .next/standalone/server.js`. Env vars: NODE_ENV, NEXT_PUBLIC_API_URL (hardcoded to the backend Render URL), NEXT_PUBLIC_RAZORPAY_KEY (`sync: false`).

---

## Environment Variables Reference

### Backend
- `DATABASE_URL` — Neon DB PostgreSQL connection string (required)
- `MONGODB_URI` — MongoDB Atlas connection string (optional — falls back to PG canvas_json column)
- `JWT_SECRET` — Random 48+ byte secret for signing JWTs (required in production)
- `PORT` — defaults to 5000
- `NODE_ENV` — development or production
- `FRONTEND_URL` — used for CORS in production
- `PDF_OUTPUT_DIR` — filesystem path for PDFs, defaults to /tmp/prints
- `TRACKCOURIER_API_KEY` — optional; tracking works without it but returns errors on the track endpoint

### Frontend
- `NEXT_PUBLIC_API_URL` — backend URL (if unset, the Next.js rewrite proxies `/api/*` to the backend)
- `NEXT_PUBLIC_RAZORPAY_KEY` — Razorpay public key (`rzp_test_...` or `rzp_live_...`)

---

## Key Business Rules and Design Decisions

1. **Indian address handling**: All address fields use TEXT with no character limit — never VARCHAR. Supports long landmark-based addresses like "Opposite Hanuman Mandir, Near Water Tank, Sector 14-B, Rohini, North West Delhi - 110085". The checkout form's PIN code field auto-fills city and state using the free public India PIN API (`api.postalpincode.in`).

2. **Hybrid database strategy**: PostgreSQL holds all structured relational data. MongoDB holds canvas JSON payloads (which are large, deeply nested objects that would bloat relational rows). If MongoDB is unavailable, the system gracefully degrades by storing canvas JSON in the PostgreSQL `canvas_json` (JSONB) column on the orders table. No functionality is lost.

3. **JWT RBAC**: Three roles — `b2c`, `b2b`, `admin`. The `authenticate` middleware validates every protected route. The `requireRole` factory restricts specific endpoints. B2B customers in the design studio get a locked canvas mode where brand-layer objects cannot be moved or edited.

4. **Bleed and safe zone**: Every product has a bleed margin (default 3mm) and safe zone (default 3mm). The design studio shows the bleed boundary as a red dashed rectangle and the safe zone as a green dashed rectangle — both are non-selectable guides. The PDF engine also draws these guides into the output PDF for the press operator.

5. **PDF coordinate mapping**: The generated PDF includes bleed on all four sides. Every canvas element's pixel coordinates are mapped proportionally to PDF points, then offset by the bleed amount in both x and y so content lands correctly inside the bleed zone.

6. **LOD for 3D performance**: The Three.js viewer uses Level of Detail — switching between a 2,048-triangle mesh (close up) and a 32-triangle mesh (far away). This is critical for mobile devices where a high-poly mesh at full scale would crash the GPU.

7. **Live 3D texture bridge**: The raw HTMLCanvasElement from Fabric.js is passed directly into Three.js as a `CanvasTexture`. Three.js marks it `needsUpdate = true` every animation frame. This means design changes in the 2D editor reflect instantly in the 3D view without any serialisation or round-trip.

8. **Fallback / offline mode**: The frontend always has `MOCK_PRODUCTS` baked in. If the backend API is unreachable, every page falls back gracefully to mock data. Checkout also falls back to a mock order ID so the full UI flow can be demoed without a live backend.

9. **Fabric.js and Three.js SSR safety**: Both libraries require a real DOM and browser APIs that do not exist in Node.js. Both are dynamically imported inside `useEffect` hooks that only run on the client. The `canvas` npm package is also marked as a webpack external to prevent server-side bundle failures.

10. **UUID validation**: Product and order controllers validate ID parameters against a UUID regex before querying. This prevents database errors when mock IDs (like `mock-bc-1`) reach the API.

11. **TypeScript cast pattern**: When casting Mongoose `lean()` results to a typed shape, always go through `unknown` first: `(doc as unknown as { canvasJson: object })`. Direct casts from Mongoose internal types to custom interfaces fail TypeScript's strict overlap check.

12. **Backend root URL**: The Express server has a root GET `/` handler that returns a JSON welcome response. Without this, visiting the backend URL in a browser returns the custom 404 handler, which looks like a broken deployment.

13. **Security**: PDF filenames are sanitised with `path.basename` to prevent directory traversal. CORS is locked to `FRONTEND_URL` in production. Backend runs as a non-root Docker user. Body limit is 50mb for base64 image payloads. JWT secrets must be set before production deployment.

14. **Phase 2 scope**: Phase 2 adds MongoDB hybrid storage, JWT authentication infrastructure, Redux state management, the Fabric.js `Editor2D` component, the Three.js `Viewer3D` component with LOD, the logistics API (AWB + webhook + tracking proxy), Ghostscript-based PDF preflight, and PIN code auto-fill in checkout. The `packaging` and `apparel` product categories are added to the schema but no products of those types are seeded yet. A full admin dashboard and user account system are Phase 3.

---

## Initial Setup Steps (for a new developer)

1. Create the folder structure as specified above.
2. Create a Neon DB project and copy the PostgreSQL connection string.
3. Create a MongoDB Atlas free cluster (`M0`), add `0.0.0.0/0` to the IP whitelist, and copy the connection string (replace `<password>` in the string).
4. Generate a JWT secret by running: `node -e "console.log(require('crypto').randomBytes(48).toString('hex'))"`
5. In the backend folder, create a `.env` file with `DATABASE_URL`, `MONGODB_URI`, and `JWT_SECRET` set.
6. Run the migration script to create all tables and seed data.
7. In the frontend folder, create a `.env.local` file with `NEXT_PUBLIC_API_URL=http://localhost:5000`.
8. Start the backend dev server, then the frontend dev server. Dependencies are installed automatically — no manual `npm install` needed in Docker or Render deployments.
9. To run in Docker, copy the `.env` to the project root and run `docker-compose up --build`.
10. To deploy to Render, push to the `main` branch. Render auto-deploys when it detects a push to the branch it is watching. Set `DATABASE_URL`, `MONGODB_URI`, `JWT_SECRET`, and `NEXT_PUBLIC_RAZORPAY_KEY` as secret environment variables in the Render dashboard (these are marked `sync: false` in render.yaml, so Render will not fill them automatically).


---

## What This Project Is

Build a full-stack, production-grade **web-to-print e-commerce platform** called **Britannia Digi Print**. It is a web application where customers can browse print products (business cards, flyers, labels), design them using an online canvas tool, and place orders with payment. The backend generates professional, print-ready PDF files from the customer's designs.

The platform is intended for the Indian market, dispatching from Mumbai, serving customers across all Indian PIN codes.

---

## Technology Stack

### Backend
- Runtime: Node.js with TypeScript
- Framework: Express.js
- Database: PostgreSQL hosted on Neon DB (serverless cloud Postgres)
- PDF generation: PDFKit library
- ORM / DB access: Raw SQL using the `pg` (node-postgres) library — no ORM
- Authentication: None in this phase (Phase 1 MVP)
- Unique ID generation: `uuid` library (v4 UUIDs everywhere)

### Frontend
- Framework: Next.js 14 with the App Router
- Language: TypeScript
- Styling: Tailwind CSS with a fully custom design system
- Design canvas: Fabric.js version 5 for the interactive design studio
- HTTP client: Axios and native fetch (both used)
- Fonts: Inter (body) and Playfair Display (headings), loaded from Google Fonts
- Payment: Razorpay (loaded via CDN script tag, not npm)

### Infrastructure and Deployment
- Containerisation: Docker with multi-stage builds for both backend and frontend
- Local orchestration: Docker Compose
- Cloud deployment: Render.com (both services on the free plan)
- Database: Neon DB (PostgreSQL, serverless, cloud-hosted)
- Environment variables: managed through `.env` files locally and Render's dashboard in production

---

## Project Folder Structure

The entire project lives inside a single root folder. The root contains two main sub-folders — `backend` and `frontend` — plus the shared infrastructure files. Do not place any code at the root level except for Docker and deployment config.

```
/                        ← project root
├── docker-compose.yml
├── render.yaml
├── backend/
│   ├── Dockerfile
│   ├── package.json
│   ├── tsconfig.json
│   └── src/
│       ├── index.ts
│       ├── controllers/
│       │   ├── orderController.ts
│       │   ├── pdfController.ts
│       │   └── productController.ts
│       ├── db/
│       │   ├── connection.ts
│       │   ├── migrate.ts
│       │   └── schema.sql
│       ├── routes/
│       │   └── index.ts
│       └── services/
│           └── pdfService.ts
└── frontend/
    ├── Dockerfile
    ├── next.config.js
    ├── next-env.d.ts
    ├── package.json
    ├── postcss.config.js
    ├── tailwind.config.ts
    ├── tsconfig.json
    ├── vercel.json
    ├── public/          ← empty folder, must exist
    └── src/
        ├── app/
        │   ├── globals.css
        │   ├── layout.tsx
        │   ├── page.tsx
        │   ├── checkout/
        │   │   └── page.tsx
        │   ├── design-studio/
        │   │   └── [id]/
        │   │       └── page.tsx
        │   └── product/
        │       └── [id]/
        │           └── page.tsx
        ├── components/
        │   ├── Navbar.tsx
        │   ├── PricingTable.tsx
        │   └── ProductCard.tsx
        ├── lib/
        │   ├── api.ts
        │   └── products.ts
        └── types/
            └── index.ts
```

---

## Backend — Detailed Specification

### Package Configuration (backend/package.json)
- Project name: `britannia-digi-print-backend`
- Scripts needed: `dev` (runs ts-node-dev with respawn and transpile-only flags), `build` (runs tsc), `start` (runs compiled `dist/index.js` with plain node), `migrate` (runs the migration file with ts-node)
- Runtime dependencies: `express`, `cors`, `dotenv`, `pg`, `pdfkit`, `uuid`
- Dev dependencies: TypeScript, ts-node, ts-node-dev, and all the `@types` packages for the above

### TypeScript Config (backend/tsconfig.json)
- Target: ES2020, module: CommonJS
- `outDir` is `./dist`, `rootDir` is `./src`
- Enable `esModuleInterop`, `strict`, `skipLibCheck`, and `resolveJsonModule`

### Database Connection (backend/src/db/connection.ts)
- Use the `pg` Pool class
- Read the connection string from the `DATABASE_URL` environment variable — throw an error at startup if it is not set
- Enable SSL with `rejectUnauthorized: true` (required for Neon DB)
- Pool settings: max 10 connections, idle timeout 30 seconds, connection timeout 10 seconds
- Register a pool-level error handler that logs unexpected errors on idle clients
- Export a named `query` helper function that wraps `pool.query`, logs the first 80 characters of the SQL text, duration, and row count for every query

### Database Schema (backend/src/db/schema.sql)
This is a PostgreSQL schema. The migration script reads this file and executes it all at once. Use `IF NOT EXISTS` on all create statements so it is safe to re-run.

Enable the `uuid-ossp` and `pgcrypto` extensions.

Create three PostgreSQL ENUM types:
1. `product_category` — values: business_card, flyer, label, poster, brochure
2. `order_status` — values: pending, payment_confirmed, in_production, dispatched, delivered, cancelled
3. `paper_finish` — values: matte, gloss, soft_touch, uncoated

Create four tables:

**users table**: UUID primary key (auto-generated), name (VARCHAR 255, not null), email (VARCHAR 320, not null, unique), password_hash (TEXT), phone (VARCHAR 15), address (TEXT — not VARCHAR, because Indian addresses can be very long with landmark descriptions), city (VARCHAR 100), state (VARCHAR 100), pincode (VARCHAR 10), gstin (VARCHAR 15 for B2B GST numbers), created_at and updated_at (TIMESTAMPTZ with NOW() defaults). Add an index on the email column.

**products table**: UUID primary key, name (VARCHAR 255), category (the product_category enum), description (TEXT), base_price (NUMERIC 10,2 — the price for the minimum quantity), width_mm and height_mm (NUMERIC 8,2), bleed_mm (NUMERIC 4,2, default 3.0), safe_zone_mm (NUMERIC 4,2, default 3.0), paper_finish (the enum, default matte), paper_gsm (INTEGER, default 350), min_quantity (INTEGER, default 50), thumbnail_url (TEXT), is_active (BOOLEAN, default TRUE), created_at.

Seed the products table with six products on initial migration using `ON CONFLICT DO NOTHING`:
- Standard Business Card: 85×55mm, matte, 350gsm, min 100 pcs, base price ₹299.00
- Gloss Business Card: 85×55mm, gloss, 350gsm, min 100 pcs, base price ₹349.00
- A5 Flyer: 148×210mm, gloss, 130gsm, min 100 pcs, base price ₹599.00
- A4 Flyer: 210×297mm, gloss, 130gsm, min 50 pcs, base price ₹899.00
- Round Label 50mm: 50×50mm diameter, gloss, 90gsm, min 250 pcs, bleed 2mm, base price ₹199.00
- Rectangle Label 90×55mm: 90×55mm, matte, 90gsm, min 250 pcs, bleed 2mm, base price ₹249.00

**orders table**: UUID primary key, user_id (UUID, foreign key to users, SET NULL on delete — nullable for guest orders), product_id (UUID, foreign key to products, not null), quantity (INTEGER, positive check constraint), unit_price and total_price (NUMERIC 10,2), shipping_address (TEXT — not VARCHAR, same reason as users.address), billing_address (TEXT), customer_name (VARCHAR 255), customer_email (VARCHAR 320), customer_phone (VARCHAR 15, nullable), canvas_json (JSONB — stores the Fabric.js canvas state at time of order), pdf_path (TEXT — filesystem path of generated PDF), pdf_url (TEXT — public URL for PDF download), razorpay_order_id (TEXT), razorpay_payment_id (TEXT), status (the order_status enum, default pending), notes (TEXT for special instructions), created_at and updated_at. Add indexes on user_id, status, and created_at descending.

**pricing_tiers table**: UUID primary key, product_id (UUID, foreign key with CASCADE delete), quantity (INTEGER), unit_price (NUMERIC 10,2), total_price as a generated stored column (quantity times unit_price). Unique constraint on (product_id, quantity) pair.

Seed pricing tiers using a CROSS JOIN pattern with `ON CONFLICT DO NOTHING`:
- Business cards: 100 pcs @ ₹2.99, 250 @ ₹2.49, 500 @ ₹1.99, 1000 @ ₹1.49 per piece
- Flyers: 50 pcs @ ₹11.98, 100 @ ₹8.99, 250 @ ₹6.99, 500 @ ₹5.49 per piece
- Labels: 250 pcs @ ₹0.99, 500 @ ₹0.79, 1000 @ ₹0.59, 2500 @ ₹0.45 per piece

Create an `update_updated_at_column` trigger function in PL/pgSQL that sets `NEW.updated_at = NOW()` and apply it as a BEFORE UPDATE trigger on both the users and orders tables.

### Migration Script (backend/src/db/migrate.ts)
Read the schema.sql file from the same directory using `__dirname`, connect a client from the pool, execute the entire SQL string in one query, log success and then release the client and end the pool. Exit with code 1 on failure.

### Main Server Entry (backend/src/index.ts)
- Load dotenv at the top
- Read PORT from environment, default to 5000, parse as integer
- Configure CORS: in development allow any localhost port using a regex (`/^http:\/\/localhost:\d+$/`); in production only allow the URL from `FRONTEND_URL` environment variable. Enable credentials.
- Set JSON body limit to 50mb (needed because the design studio sends base64-encoded images in the request body)
- Add a simple request logger middleware that logs timestamp, method, and path
- Mount all routes under the `/api` prefix using a router imported from `./routes`
- Add a 404 handler that returns `{ success: false, error: 'Route not found' }`
- Add a global error handler that catches unhandled errors and returns 500
- Listen on `0.0.0.0` (not just localhost) so Docker can reach it from outside the container

### API Routes (backend/src/routes/index.ts)
All routes are prefixed with `/api` by the main server. Define:
- `GET /health` — returns `{ status: 'ok', service: 'Britannia Digi Print API', timestamp: ISO string }`
- `GET /products` — calls listProducts controller
- `GET /products/:id` — calls getProduct controller
- `POST /orders` — calls createOrder controller
- `GET /orders/:id` — calls getOrder controller
- `PATCH /orders/:id/status` — calls updateOrderStatus controller
- `POST /generate-pdf` — calls generatePdf controller
- `GET /pdfs/:filename` — serves generated PDF files from the output directory as a file download. Sanitize the filename using `path.basename` to prevent path traversal attacks. Return 404 JSON if the file does not exist. Set Content-Type to application/pdf and Content-Disposition to attachment.

### Product Controller (backend/src/controllers/productController.ts)

**listProducts**: Query all active products with their pricing tiers. Use a LEFT JOIN between products and pricing_tiers, aggregate the tiers into a JSON array using `json_agg` and `json_build_object`, filter out nulls with a FILTER clause, order tiers by quantity, and use COALESCE to return an empty array if there are no tiers. Return `{ success: true, data: rows }`.

**getProduct**: Same query as above but filtered by the provided ID. Before querying the database, validate the ID matches the UUID format using a regex — if it is not a valid UUID (for example, mock IDs like `mock-bc-1`), immediately return 404. Return 404 if no row found.

### Order Controller (backend/src/controllers/orderController.ts)

**createOrder**: Accept the request body typed as an object with: productId, quantity, customerName, customerEmail, optional customerPhone, shippingAddress, billingAddress, optional canvasJson (object), optional razorpayOrderId, optional notes. Validate all required fields are present. Query the product and its matching pricing tier in one join (join on both product_id and quantity matching). If no matching tier, fall back to the product's base_price. Calculate totalPrice as unitPrice times quantity. Generate a new UUID for the order. Insert into the orders table. Return 201 with `{ success: true, data: { orderId, totalPrice, unitPrice, status: 'pending' } }`.

**getOrder**: Query the order joined with its product to also return product_name, category, width_mm, height_mm. Return 404 if not found.

**updateOrderStatus**: Accept status and optional razorpayPaymentId in the body. Update the order using COALESCE so the payment ID is only updated if a new one is provided (preserving the existing value otherwise).

### PDF Controller (backend/src/controllers/pdfController.ts)
Accept a payload with: productId, optional productName, optional widthMm, optional heightMm, optional bleedMm, canvasWidthPx, canvasHeightPx, and an `objects` array. Validate that productId and objects array are present.

If widthMm or heightMm are missing and the productId is a valid UUID, look up the product dimensions from the database and fill them in as defaults.

Apply safe defaults: bleedMm defaults to 3, canvasWidthPx to 800, canvasHeightPx to 500, productName to 'Print Product'.

Call the generatePrintPdf service and return `{ success: true, data: { pdfUrl, filename, message } }`.

### PDF Service (backend/src/services/pdfService.ts)
This is the most complex part of the backend.

Define three internal interfaces for the canvas objects the service understands:
- Text objects (types: 'textbox', 'i-text', 'text'): has text content, left/top position, width/height, fontSize, fontFamily, fill color, and optional fontWeight, fontStyle, textAlign, scaleX, scaleY, angle
- Image objects (type: 'image'): has src (base64 data URL), left/top, width/height, optional scaleX, scaleY, angle
- Rect objects (type: 'rect'): has left/top, width/height, fill color, optional stroke, strokeWidth, rx/ry corner radius

Define the `CanvasPayload` interface (exported) with: productId, productName, widthMm, heightMm, bleedMm, canvasWidthPx, canvasHeightPx, objects array, optional background color string.

Define the `PdfResult` interface (exported) with: pdfPath, pdfUrl, filename.

Write two helper functions:
1. `mmToPt(mm)` — converts millimetres to PDF points using the factor 2.8346
2. `hexToRgb(hex)` — strips the hash sign, parses each two-character hex pair, divides by 255 to get normalized 0–1 RGB values for PDFKit
3. `canvasToPdfCoords(canvasX, canvasY, canvasW, canvasH, pdfWidthPt, pdfHeightPt)` — maps canvas pixel coordinates to PDF point coordinates proportionally

The main `generatePrintPdf` function is async and returns a Promise of PdfResult. It:
1. Reads the PDF output directory from the `PDF_OUTPUT_DIR` environment variable, defaulting to `/tmp/prints`
2. Creates the directory if it does not exist
3. Generates a unique filename like `print_<uuid>.pdf`
4. Calculates total document dimensions in points: product dimensions plus bleed on all four sides
5. Creates a PDFDocument with zero margin, sized to the full bleed dimensions. Fill the PDF info block with title, author (Britannia Digi Print), subject, keywords, creator, and producer. Set pdfVersion to 1.4 (required for print-ready output intent)
6. Pipes the document to a write stream
7. Fills the entire page with the background color (default white if transparent or not provided)
8. Loops through all canvas objects and renders each:
   - For rects: translate coordinates, skip if no fill, draw filled rectangle offset by bleedPt on each side
   - For text objects: translate coordinates, calculate scale factor as pdfWidthPt divided by canvasWidthPx, apply that scale to fontSize and multiply by scaleX, set fill color, render text with width and text alignment, offset by bleedPt
   - For images: translate coordinates, strip the data URL prefix (`data:image/...;base64,`), decode from base64 into a Buffer, render using doc.image(), offset by bleedPt
9. Draw two dashed guide lines after all content: a red dashed rectangle at the bleed boundary (offset by bleedPt from each edge), and a green dashed rectangle at the safe zone boundary (bleedPt plus safeZonePt from each edge)
10. Call doc.end() and resolve the promise when the write stream finishes, returning `{ pdfPath, pdfUrl: '/api/pdfs/<filename>', filename }`

---

## Backend Docker Setup

### backend/Dockerfile
Multi-stage build with two stages:

**Builder stage** (node:20-alpine): copy package files, run `npm ci`, copy tsconfig.json and src, run `npm run build` to compile TypeScript to dist.

**Runner stage** (node:20-alpine): set NODE_ENV to production, create a non-root user and group called `expressjs` with uid/gid 1001, copy package files, run `npm ci --only=production`, copy the compiled `dist` folder from the builder stage, create `/tmp/prints` directory and set ownership to the expressjs user, switch to that user, expose port 5000, add a healthcheck using wget on the health endpoint.

---

## Frontend — Detailed Specification

### Package Configuration (frontend/package.json)
- Project name: `britannia-digi-print-frontend`
- Scripts: dev, build, start, lint (standard Next.js scripts)
- Dependencies: `next` at version 14.2.5, `react` and `react-dom` at v18, `fabric` at version 5, `axios`
- Dev dependencies: TypeScript, all @types packages, autoprefixer, eslint, eslint-config-next, postcss, tailwindcss

### TypeScript Config (frontend/tsconfig.json)
- Target ES5, lib includes dom and dom.iterable and esnext
- Strict mode on, jsx preserve
- Path alias: `@/*` maps to `./src/*`
- Next.js plugin in the plugins array

### Next.js Config (frontend/next.config.js)
- Enable React strict mode
- Set output to `standalone` (required for Docker deployment)
- Configure allowed image domains: localhost:5000 and `*.neon.tech`
- Set up a URL rewrite: any request to `/api/:path*` in the frontend gets proxied to the backend URL (read from `NEXT_PUBLIC_API_URL` environment variable, with a fallback to the Render backend URL). This rewrite lets the frontend make API calls to `/api/...` without CORS issues in production.
- Configure webpack to mark the `canvas` npm package as an external (Fabric.js depends on canvas for Node.js, but we only use it in the browser, so we exclude it from the server bundle)

### Tailwind Config (frontend/tailwind.config.ts)
Content paths cover all files in src/pages, src/components, and src/app.

Custom theme extensions:
- **Colors**: a `brand` namespace with: navy (#0D1B3E — the primary dark background), navy-light (#152754), gold (#C9A84C — the primary accent), gold-light (#E2C47A), cream (#FDF8F0), charcoal, muted, success (green), danger (red), ink (near-black)
- **Font families**: sans uses Inter, display uses Playfair Display, mono uses JetBrains Mono
- **Background images**: named gradients — hero-gradient (135deg from navy to slightly lighter navy), gold-gradient, card-gradient (subtle white translucency), section-gradient
- **Box shadows**: brand (gold glow), card (dark drop shadow), glow (larger gold ambient glow)
- **Animations**: fade-up, fade-in, shimmer, pulse-gold
- **Keyframes**: fadeUp (moves up 20px while fading in over 0.6s), fadeIn, shimmer (background-position cycle), pulseGold (expanding ring glow)

### Global CSS (frontend/src/app/globals.css)
Import Inter and Playfair Display from Google Fonts at the top.

Import Tailwind base, components, utilities layers.

Define CSS custom properties in `:root` for each brand color.

Base layer:
- Universal box-sizing
- Smooth scroll behaviour on html
- Body gets the navy background, white text, Inter font, antialiased rendering, and a linear gradient from navy to a slightly darker shade as the full-height background
- h1/h2/h3 use the display font family
- Custom text selection color (brand gold at 30% opacity background)
- Custom scrollbar: 6px wide, navy track, gold thumb with 3px border radius

Components layer — define these reusable CSS classes:
- `.text-gold-gradient`: a repeating gold-to-gold-light gradient clipped to text
- `.glass-card`: white at 4% opacity background, 12px backdrop blur, 8% white border, 16px border radius
- `.gold-divider`: 2px tall line with a transparent-gold-transparent gradient
- `.btn-primary`: gold gradient background, brand-navy text, rounded-xl, bold, lifts 2px on hover with stronger shadow
- `.btn-secondary`: transparent background, gold text and border, lifts 1px on hover with gold tint background
- `.input-field`: dark semi-transparent background, white/10 border, focuses to gold border
- `.section-heading`: large display font, white, with a child span that applies the gold gradient

Utilities layer: define animation delay utility classes (animate-delay-100, animate-delay-200, etc.)

### TypeScript Types (frontend/src/types/index.ts)
Define and export these interfaces:

**PricingTier**: quantity (number), unit_price (string), total_price (string) — all numeric values come as strings from the database

**Product**: id, name, category (the union type of valid categories), description, base_price (string), width_mm (string), height_mm (string), bleed_mm (string), safe_zone_mm (string), paper_finish (union type), paper_gsm (number), min_quantity (number), thumbnail_url (string or null), pricing_tiers (PricingTier array), is_active (boolean)

**Order**: all order fields matching the database schema

**CreateOrderPayload**: productId, quantity, customerName, customerEmail, optional customerPhone, shippingAddress, billingAddress, optional canvasJson, optional razorpayOrderId, optional notes

**GeneratePdfPayload**: productId, optional productName, widthMm, heightMm, bleedMm, canvasWidthPx, canvasHeightPx, objects array of CanvasObject, optional background

**CanvasObject**: has a `type` field of the CanvasObjectType union, plus any other properties via index signature

Also declare the Razorpay global on `window` with a RazorpayOptions interface containing: key, amount, currency, name, description, optional order_id, and a handler callback that receives an object with razorpay_payment_id.

### API Client (frontend/src/lib/api.ts)
Read `NEXT_PUBLIC_API_URL` from the environment. If set, append `/api` to it; otherwise use just `/api` (which the Next.js rewrite will proxy to the backend).

Write a private `apiFetch` generic helper that calls fetch, parses JSON, checks `res.ok` and `data.success`, throws if either fails, and returns `data.data`.

Export these functions:
- `fetchProducts()` — GET /products, returns Product array
- `fetchProduct(id)` — GET /products/:id, returns Product
- `createOrder(payload)` — POST /orders, returns `{ orderId, totalPrice, status }`
- `generatePdf(payload)` — POST /generate-pdf, returns `{ pdfUrl, filename, message }`

### Static Product Catalog (frontend/src/lib/products.ts)
This file serves as the fallback when the backend API is unavailable. Define a `MOCK_PRODUCTS` constant array of Product objects matching exactly the six seeded products in the database, using string IDs like `mock-bc-1`, `mock-bc-2`, `mock-flyer-1`, `mock-flyer-2`, `mock-label-1`, `mock-label-2`.

Also export:
- `CATEGORY_LABELS`: a Record mapping category enum values to human-readable labels (for example, business_card → 'Business Card')
- `FINISH_LABELS`: a Record mapping paper_finish values to labels (for example, matte → 'Matte', gloss → 'Gloss')

---

## Frontend Pages

### Root Layout (frontend/src/app/layout.tsx)
Set the global metadata: site title template with the brand suffix, description, keywords array, and OpenGraph tags. Render the Navbar component above the main content, and a footer below the main content that shows the copyright year and a tagline.

### Home Page (frontend/src/app/page.tsx)
Set page-level metadata for SEO.

The page has three major sections:

**Hero section**: A full-width section with decorative blurred circular gradients in the background (brand gold at 5% opacity). Contains a small animated badge that pulses, an h1 headline ("Print that Commands Attention") where "Commands" is rendered with the gold gradient text, a descriptive paragraph, and two CTA buttons: one that scrolls to the product catalog section and one that links to the design studio with a mock product ID. Below the headline, a four-column stats strip shows: 10,000+ happy customers, 48hr turnaround, 99.8% quality pass rate, 25+ cities served.

**Product Catalog section**: Anchored with id="catalog". Has a heading. Then for each of the three categories (business_card, flyer, label): render a category section with a heading using the category label, then a responsive grid of ProductCard components for products in that category. The products come from the MOCK_PRODUCTS constant (the API fetching happens on the product detail page, not here).

**Features section**: A four-column grid (two columns on mobile) where each cell shows an emoji icon, a title, and a description for the four platform capabilities: online design, print-ready PDF generation, pan-India delivery, and preflighting.

### Product Detail Page (frontend/src/app/product/[id]/page.tsx)
A client component. Reads the product ID from URL params. On mount, tries to fetch from the API; if that fails or returns non-success, falls back to the MOCK_PRODUCTS array.

The layout is a two-column grid on large screens.

**Left column — Product Visual**: A glass card with a preview of the product at approximate scale, showing dashed red border for bleed zone and dashed green border for safe zone. Below the preview, a small legend explaining the colour coding. Category icon and finish information shown.

**Right column — Product Details**: Breadcrumb navigation (Products / Category / Product Name). Product name in display font. Description. A specification grid showing dimensions, paper finish, paper weight (gsm), and minimum quantity. A gold divider. The PricingTable component for selecting quantity. Below that, two action buttons: "Design Now" and "Add to Cart". Design Now stores the product and selected tier in sessionStorage and navigates to the design studio. Add to Cart stores them and navigates to checkout.

Include a loading spinner (spinning gold-bordered circle) while the product is loading, and a "Product not found" fallback with a back link.

### Design Studio Page (frontend/src/app/design-studio/[id]/page.tsx)
A client component. This is the most complex page in the frontend.

**Product loading**: On mount, check sessionStorage for `selectedProduct` first. If found, use it. Otherwise look up the mock products array by ID.

**Fabric.js initialization**: Import Fabric.js dynamically on the client side (never import at the top level, to avoid server-side rendering failures because Fabric requires a DOM). Use a `useEffect` that only runs when the canvas ref and product are ready. The canvas size in pixels is calculated by multiplying the product's width and height in millimetres by a constant factor of 3.5 pixels per mm, capped at 800×500 pixels. The bleed and safe zone pixel sizes are the bleed and safe zone mm values multiplied by the same 3.5 factor.

After creating the Fabric canvas:
- Add a non-selectable, non-evented rect for the bleed boundary: red dashed border, transparent fill, positioned at bleedPx inset from all edges, named `__bleed__`
- Add a non-selectable, non-evented rect for the safe zone: green dashed border, transparent fill, further inset by safeZonePx, named `__safe__`
- Register a canvas modification listener that serializes the canvas to JSON and pushes it onto the undo history stack on every object addition, modification, or removal

**Toolbar**: The design studio has a toolbar with these actions:
- Add Text: creates a Fabric IText object centred in the safe zone, with the current active font size, active color, and sensible defaults
- Upload Image: triggers a hidden file input, reads the selected file as a data URL, creates a Fabric Image object from it, scales it to fit within the canvas while preserving aspect ratio, centres it
- Add Shape: creates a Fabric Rect with rounded corners, transparent fill, gold stroke
- Delete Selected: calls canvas.getActiveObject() and canvas.remove() on it
- Undo: pops the last history entry and calls canvas.loadFromJSON()
- Color picker: an `<input type="color">` that updates a `activeColor` state variable and changes the fill of the currently selected text object
- Font size input: a number input that updates `activeFontSize` state and changes the font size of the currently selected text object

**Generate PDF button**: Collects the canvas dimensions, serializes the canvas to JSON, filters out the guide rectangles (those named `__bleed__` or `__safe__`) from the objects array, and sends the payload to the `generatePdf` API function. On success, displays the result section.

**Result section**: After successful PDF generation, display a download link (using the pdfUrl), a "Proceed to Checkout" button that stores the product in sessionStorage and navigates to checkout, and the success message from the API.

The page also manages a loading state while generating ("Generating Print-Ready PDF...") and an error state for failures.

### Checkout Page (frontend/src/app/checkout/page.tsx)
A client component with a three-step flow managed by a `step` state variable: `details`, `payment`, `success`.

**Load data on mount**: Read `selectedProduct` and `selectedTier` from sessionStorage.

**Load Razorpay on mount**: Dynamically append the Razorpay checkout script tag to the document body. Remove it on unmount.

**Form state**: Track customerName, customerEmail, customerPhone, shippingAddress, billingAddress, a `sameAsBilling` checkbox (defaults to true), and notes.

**Same-as-billing logic**: When sameAsBilling is checked and the user types in shippingAddress, automatically copy the value into billingAddress.

**Step 1 — Customer Details**: Show a summary sidebar with the selected product name, quantity, and total price in rupees. Show a form with all the customer fields. The shipping address is a textarea (because Indian addresses are long). Show the "same as billing" checkbox. If unchecked, show a separate billing address textarea. Show field-level validation error messages. A "Continue to Payment" button submits the form, calls createOrder API, stores the returned orderId, and moves to the payment step. If the API call fails in development, generate a mock order ID so the demo still works.

**Step 2 — Payment**: Show a summary of the order. Show an "Order Created" confirmation with the orderId. Show a "Pay with Razorpay" button that opens the Razorpay payment modal. The Razorpay options include: the key from `NEXT_PUBLIC_RAZORPAY_KEY` environment variable, the amount converted to paise (multiply rupees by 100), INR currency, the business name "Britannia Digi Print", product description with quantity, and a handler callback that stores the payment ID and calls updateOrderStatus API to set status to `payment_confirmed`, then moves to the success step.

**Step 3 — Success**: Show a success message, order ID, payment ID, and a "Back to Products" link.

---

## Frontend Components

### Navbar (frontend/src/components/Navbar.tsx)
Sticky top navigation with backdrop blur. Contains:
- Left side: a logo with a gold gradient square containing the letter "B" and the text "Britannia" (in display font) and "DIGI PRINT" (in monospace with wide tracking)
- Center/right: navigation links for "Products" (goes to /) and "My Orders" (goes to /checkout), plus an "Order Now" CTA button
- Active link state: the current path link is highlighted in brand gold
- Mobile: a hamburger button that shows a mobile menu overlay. The hamburger button animates its three bars into an X when open.

### PricingTable (frontend/src/components/PricingTable.tsx)
A grid of quantity selector cards. Each card shows the quantity number, "pieces" label, unit price in rupees per piece, total price, and a savings percentage badge (calculated relative to the smallest quantity tier's unit price). The highest-quantity tier gets a "Best Value" badge at the top. The selected card has a gold border and background tint. On selection, call the onSelect callback with the full tier object.

### ProductCard (frontend/src/components/ProductCard.tsx)
A card component that shows a product in the catalog. Each category has a unique color scheme (blue for business cards, purple for flyers, emerald for labels, etc.) used for the gradient background and border. The card shows: a category icon emoji in a colored rounded square, a category badge label, the product name, a short description (clamped to two lines), a four-cell spec grid (dimensions, finish, gsm, minimum quantity), a gold divider, and at the bottom: the starting price per piece (minimum across all tiers) and a "View Options →" button that links to the product detail page.

---

## Frontend Docker Setup

### frontend/Dockerfile
Three-stage build:

**Stage 1 — deps** (node:20-alpine): copy package files, run `npm ci`

**Stage 2 — builder** (node:20-alpine): copy node_modules from deps stage, copy all source, disable Next.js telemetry, set NODE_ENV production, ensure public directory exists, run `npm run build`

**Stage 3 — runner** (node:20-alpine): set NODE_ENV production, disable telemetry, create non-root user and group (nextjs, uid/gid 1001), copy the public folder from builder, copy the `.next/standalone` directory from builder (chown to nextjs), copy the `.next/static` directory from builder (chown to nextjs), switch to the nextjs user, expose port 3000, set PORT and HOSTNAME environment variables, healthcheck using wget.

---

## Infrastructure Files

### docker-compose.yml (at the project root)
Version 3.9. Defines two services:

**backend service** (container name: bdp-backend): builds from `./backend` using its Dockerfile, restarts unless stopped, maps host port 5000 to container port 5000, passes these environment variables: NODE_ENV=production, PORT=5000, DATABASE_URL from a `.env` file at the root, FRONTEND_URL=http://localhost:3000, PDF_OUTPUT_DIR=/tmp/prints. Mounts a named Docker volume `pdf_output` at `/tmp/prints`. Healthcheck using wget every 30s.

**frontend service** (container name: bdp-frontend): builds from `./frontend`, restarts unless stopped, maps host port 3000 to container port 3000, passes: NODE_ENV=production, NEXT_PUBLIC_API_URL=http://backend:5000 (uses the Docker internal network hostname), NEXT_PUBLIC_RAZORPAY_KEY from the environment. Depends on the backend service being healthy.

Define a named volume `pdf_output` with the local driver.

### render.yaml (at the project root)
Defines two web services on Render:

**Backend service**: name `brit-digi-1britannia-digi-print-backend`, runtime node, rootDir points to the backend folder, buildCommand `npm install && npm run build`, startCommand `node dist/index.js`, plan free. Environment variables: NODE_ENV=production, PORT=5000, DATABASE_URL marked as `sync: false` (must be set manually in the Render dashboard), PDF_OUTPUT_DIR=/tmp/prints, FRONTEND_URL set to the production frontend Render URL.

**Frontend service**: name `brit-digi-frontend`, runtime node, rootDir points to the frontend folder, buildCommand `npm install && npm run build`, startCommand `node .next/standalone/server.js`, plan free. Environment variables: NODE_ENV=production, NEXT_PUBLIC_API_URL set to the production backend Render URL, NEXT_PUBLIC_RAZORPAY_KEY marked as `sync: false`.

---

## Environment Variables Reference

### Backend (.env file or Render dashboard)
- `DATABASE_URL` — full PostgreSQL connection string for Neon DB (required, no default)
- `PORT` — defaults to 5000
- `NODE_ENV` — development or production
- `FRONTEND_URL` — the full URL of the frontend, used for CORS in production
- `PDF_OUTPUT_DIR` — filesystem path for PDF output, defaults to /tmp/prints

### Frontend (.env.local file or Render dashboard)
- `NEXT_PUBLIC_API_URL` — URL of the backend (e.g. http://localhost:5000 in development, the Render URL in production). If not set, the Next.js rewrite handles API routing.
- `NEXT_PUBLIC_RAZORPAY_KEY` — Razorpay public key (starts with `rzp_test_` for test mode or `rzp_live_` for production)

---

## Key Business Rules and Design Decisions

1. **Indian address handling**: All address fields throughout the entire system (users, orders) use TEXT with no character limit, not VARCHAR. This is intentional to support long Indian landmark-based addresses like "Opposite Hanuman Mandir, Near Water Tank, Sector 14-B, Behind Shri Ram Colony, Rohini, North West Delhi - 110085".

2. **Bleed and safe zone**: Every print product has a bleed margin (default 3mm) and a safe zone (default 3mm). The design studio always shows the bleed boundary as a red dashed rectangle and the safe zone as a green dashed rectangle on the canvas. These are non-selectable guide objects. The PDF service also draws the same red and green guide rectangles into the generated PDF for the print operator's reference.

3. **PDF coordinate system**: The generated PDF includes bleed on all four sides. Canvas pixel coordinates are mapped proportionally to PDF points accounting for this bleed offset. Every rendered element is offset by the bleed amount in both x and y directions.

4. **Fallback / offline mode**: The frontend always has a static mock product catalog baked in. If the backend API is unreachable (as happens in development without a running backend), the frontend gracefully falls back to the mock data at every stage. Checkout also falls back to a mock order ID so the entire UI flow can be demoed without a live backend.

5. **Fabric.js SSR safety**: Fabric.js must be imported dynamically at runtime, never at module level, because it uses the browser's canvas API which does not exist in the Node.js runtime that Next.js uses for server-side rendering. The canvas element is also marked as external in the webpack config for the same reason.

6. **UUID validation**: The product controller validates that the product ID matches the UUID regex before querying the database. This prevents errors when the frontend passes mock IDs (which are not valid UUIDs) to the API.

7. **Pricing tier lookup**: When creating an order, the backend queries for a pricing tier where the quantity exactly matches what the customer selected. If no exact tier is found, it falls back to the product's base_price. This handles edge cases where a customer enters a custom quantity.

8. **Security**: PDF file serving sanitises the filename with `path.basename` to prevent directory traversal attacks. CORS is strictly limited to the configured frontend origin in production. The backend runs as a non-root user inside Docker. Body size limit is set permissively (50mb) for base64 image payloads.

9. **Phase 1 MVP scope**: This build covers only 2D flat print products: business cards, flyers, and labels. Products for posters and brochures are in the database schema (the ENUM includes them) but no products of those categories are seeded. Authentication, user accounts, and admin dashboard are not in scope for Phase 1.

---

## Initial Setup Steps (for a new developer)

1. Create the folder structure as specified above.
2. Create a Neon DB project and copy the connection string.
3. In the backend folder, create a `.env` file with `DATABASE_URL` set to your Neon connection string.
4. Install backend dependencies and run the migration script to create all tables and seed data.
5. In the frontend folder, create a `.env.local` file with `NEXT_PUBLIC_API_URL=http://localhost:5000`.
6. Install frontend dependencies.
7. Start the backend dev server, then the frontend dev server.
8. To run in Docker, copy the `.env` file to the project root, then run `docker-compose up --build`.
9. To deploy to Render, push the entire project (including the `render.yaml`) to a GitHub repository, connect it to a Render account, and set the `DATABASE_URL` and `NEXT_PUBLIC_RAZORPAY_KEY` secret environment variables in the Render dashboard.
