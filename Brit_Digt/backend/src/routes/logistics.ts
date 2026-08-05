import { Router, Request, Response } from 'express';
import { query } from '../db/connection';

const router = Router();

// ── Internal courier-status → order_status mapping ─────────────────────
const COURIER_STATUS_MAP: Record<string, string> = {
  in_transit:        'in_production',
  out_for_delivery:  'dispatched',
  delivered:         'delivered',
  rto_initiated:     'cancelled',
  rto_delivered:     'cancelled',
  pickup_scheduled:  'in_production',
  picked_up:         'in_production',
};

// ── POST /api/logistics/webhook ───────────────────────────────────────
// Receives push events from Delhivery / TrackCourier.io webhooks.
// Register this URL in your courier dashboard as the tracking webhook endpoint.
router.post('/webhook', async (req: Request, res: Response) => {
  const { awb, status, timestamp, remarks } = req.body as {
    awb?:       string;
    status?:    string;
    timestamp?: string;
    remarks?:   string;
  };

  if (!awb || !status) {
    res.status(400).json({ success: false, error: 'Missing required fields: awb, status' });
    return;
  }

  const internalStatus = COURIER_STATUS_MAP[status.toLowerCase()];

  if (!internalStatus) {
    // Unknown status — log and acknowledge without DB update (idempotent)
    console.log(`[Logistics Webhook] Unknown courier status "${status}" for AWB ${awb} — skipping`);
    res.json({ success: true, message: 'Event received but not mapped to an order status' });
    return;
  }

  try {
    // Match order by AWB stored in notes field as "AWB:<number>"
    const result = await query(
      `UPDATE orders
       SET status = $1, updated_at = NOW()
       WHERE notes ILIKE $2
       RETURNING id`,
      [internalStatus, `%AWB:${awb}%`]
    );

    if (result.rowCount === 0) {
      console.warn(`[Logistics Webhook] No order found for AWB ${awb}`);
      res.json({ success: true, message: 'No matching order found for this AWB' });
      return;
    }

    console.log(
      `[Logistics Webhook] AWB ${awb} → status "${internalStatus}" applied to ${result.rowCount} order(s)`
    );

    res.json({ success: true, message: `Order status updated to ${internalStatus}` });
  } catch (err) {
    console.error('[Logistics Webhook] DB error:', err);
    res.status(500).json({ success: false, error: 'Failed to update order status' });
  }
});

// ── GET /api/logistics/track/:awb ─────────────────────────────────────
// Proxy to TrackCourier.io free-tier tracking API.
// Set TRACKCOURIER_API_KEY in environment for authenticated requests.
router.get('/track/:awb', async (req: Request, res: Response) => {
  const { awb } = req.params;

  if (!/^[A-Z0-9]{8,20}$/i.test(awb)) {
    res.status(400).json({ success: false, error: 'Invalid AWB format' });
    return;
  }

  const apiKey = process.env.TRACKCOURIER_API_KEY;

  try {
    const response = await fetch(
      `https://api.trackcourier.io/api/track/${encodeURIComponent(awb)}`,
      {
        headers: {
          Accept:       'application/json',
          ...(apiKey ? { 'X-API-Key': apiKey } : {}),
        },
        signal: AbortSignal.timeout(8000), // 8 s timeout
      }
    );

    if (!response.ok) {
      res.status(response.status).json({
        success: false,
        error: `Tracking service returned ${response.status}. Verify AWB or check API key.`,
      });
      return;
    }

    const data = await response.json();
    res.json({ success: true, data });
  } catch (err) {
    console.error('[Logistics Track] Error:', err);
    res.status(500).json({
      success: false,
      error: 'Failed to fetch tracking information. Verify TRACKCOURIER_API_KEY is set.',
    });
  }
});

// ── POST /api/logistics/awb ───────────────────────────────────────────
// Generate an Air Waybill (AWB) for a confirmed order.
// In production: replace the mock AWB generation with a real Delhivery API call.
// Delhivery Docs: https://developer.delhivery.com/docs/create-shipment
router.post('/awb', async (req: Request, res: Response) => {
  const { orderId } = req.body as { orderId?: string };

  if (!orderId) {
    res.status(400).json({ success: false, error: 'orderId is required' });
    return;
  }

  try {
    const result = await query(
      `SELECT o.*, p.name AS product_name
       FROM orders o
       JOIN products p ON p.id = o.product_id
       WHERE o.id = $1 AND o.status = 'payment_confirmed'`,
      [orderId]
    );

    if (result.rows.length === 0) {
      res.status(404).json({
        success: false,
        error: 'Order not found or not in payment_confirmed state',
      });
      return;
    }

    const order = result.rows[0];

    // ── Mock AWB generation ───────────────────────────────────────────
    // TODO: Replace with real Delhivery API call:
    //   POST https://staging-express.delhivery.com/api/cmu/create.json
    //   with shipment data and DELHIVERY_API_KEY env var
    const mockAwb = `BDP${Date.now()}`;

    // Persist AWB into order notes and advance status to dispatched
    await query(
      `UPDATE orders
       SET notes    = TRIM(COALESCE(notes || ' ', '') || $1),
           status   = 'dispatched',
           updated_at = NOW()
       WHERE id = $2`,
      [`AWB:${mockAwb}`, orderId]
    );

    res.json({
      success: true,
      data: {
        awb:             mockAwb,
        orderId,
        customerName:    order.customer_name,
        shippingAddress: order.shipping_address,
        productName:     order.product_name,
        quantity:        order.quantity,
        trackingUrl:     `/api/logistics/track/${mockAwb}`,
        message:
          'AWB generated (mock). Set DELHIVERY_API_KEY and replace mock logic to activate real shipment booking.',
      },
    });
  } catch (err) {
    console.error('[Logistics AWB] Error:', err);
    res.status(500).json({ success: false, error: 'Failed to generate AWB' });
  }
});

export default router;
