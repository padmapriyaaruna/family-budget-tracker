import { Router, Request, Response } from 'express';
import { listProducts, getProduct } from '../controllers/productController';
import { createOrder, getOrder, updateOrderStatus } from '../controllers/orderController';
import { generatePdf } from '../controllers/pdfController';
import logisticsRouter from './logistics';
import { preflightPdf, quickPreflight } from '../services/preflightService';
import fs from 'fs';
import path from 'path';

const router = Router();

// ── Health check ──────────────────────────────────────────────────────
router.get('/health', (_req, res) => {
  res.json({ status: 'ok', service: 'Britannia Digi Print API', timestamp: new Date().toISOString() });
});

// ── Products ──────────────────────────────────────────────────────────
router.get('/products',     listProducts);
router.get('/products/:id', getProduct);

// ── Orders ────────────────────────────────────────────────────────────
router.post('/orders',              createOrder);
router.get('/orders/:id',           getOrder);
router.patch('/orders/:id/status',  updateOrderStatus);

// ── PDF generation ────────────────────────────────────────────────────
router.post('/generate-pdf', generatePdf);

// ── Preflight ─────────────────────────────────────────────────────────
// POST /api/preflight — run full Ghostscript preflight on a generated PDF path
router.post('/preflight', async (req: Request, res: Response) => {
  const { pdfPath, requiredBleedMm, minDpi } = req.body as {
    pdfPath?:         string;
    requiredBleedMm?: number;
    minDpi?:          number;
  };

  if (!pdfPath) {
    res.status(400).json({ success: false, error: 'pdfPath is required' });
    return;
  }

  // Quick sync check before spawning Ghostscript
  const quick = quickPreflight(pdfPath);
  if (!quick.valid) {
    res.status(400).json({ success: false, error: quick.error });
    return;
  }

  try {
    const result = await preflightPdf(pdfPath, { requiredBleedMm, minDpi });
    res.json({ success: true, data: result });
  } catch (err) {
    console.error('preflight error:', err);
    res.status(500).json({ success: false, error: 'Preflight check failed' });
  }
});

// ── Logistics (AWB generation, tracking, webhooks) ────────────────────
router.use('/logistics', logisticsRouter);

// ── PDF file serving ──────────────────────────────────────────────────
router.get('/pdfs/:filename', (req: Request, res: Response) => {
  const outputDir = process.env.PDF_OUTPUT_DIR || '/tmp/prints';
  const filename  = path.basename(req.params.filename); // prevent path traversal
  const filePath  = path.join(outputDir, filename);

  if (!fs.existsSync(filePath)) {
    res.status(404).json({ success: false, error: 'PDF not found' });
    return;
  }

  res.setHeader('Content-Type', 'application/pdf');
  res.setHeader('Content-Disposition', `attachment; filename="${filename}"`);
  fs.createReadStream(filePath).pipe(res);
});

export default router;
