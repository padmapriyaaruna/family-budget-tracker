import mongoose from 'mongoose';
import dotenv from 'dotenv';

dotenv.config();

const MONGO_URI = process.env.MONGODB_URI;

if (!MONGO_URI) {
  console.warn(
    '[MongoDB] MONGODB_URI not set — canvas designs will fall back to PostgreSQL canvas_json column'
  );
}

// ── Schema: Canvas Design ─────────────────────────────────────────────
// Stores serialised Fabric.js canvas JSON linked to a PostgreSQL order UUID.
// Keeping this in MongoDB avoids bloating relational rows with deeply nested JSON.
const canvasDesignSchema = new mongoose.Schema(
  {
    orderId:    { type: String, required: true, index: true }, // Postgres order UUID
    productId:  { type: String, required: true },
    canvasJson: { type: mongoose.Schema.Types.Mixed, required: true },
    version:    { type: Number, default: 1 },
  },
  { timestamps: true, collection: 'canvas_designs' }
);

export const CanvasDesign =
  mongoose.models.CanvasDesign ||
  mongoose.model('CanvasDesign', canvasDesignSchema);

// ── Connect to Atlas (non-fatal if URI is absent) ─────────────────────
export async function connectMongo(): Promise<void> {
  if (!MONGO_URI) return; // graceful degradation — canvas_json stored in PG
  if (mongoose.connection.readyState >= 1) return; // already connected

  try {
    await mongoose.connect(MONGO_URI, {
      dbName:                    'bdp_designs',
      maxPoolSize:               5,
      serverSelectionTimeoutMS:  5000,
    });
    console.log('[MongoDB] Connected to Atlas — bdp_designs');
  } catch (err) {
    // Non-fatal: system continues with PostgreSQL canvas_json column as fallback
    console.error('[MongoDB] Connection failed — using PostgreSQL canvas_json fallback:', err);
  }
}

// ── Helpers ──────────────────────────────────────────────────────────

// Save or update a canvas design document in Mongo, returns null if Mongo is unavailable
export async function saveCanvasDesign(
  orderId: string,
  productId: string,
  canvasJson: object
): Promise<string | null> {
  if (mongoose.connection.readyState < 1) return null;

  try {
    const doc = await CanvasDesign.findOneAndUpdate(
      { orderId },
      { orderId, productId, canvasJson },
      { upsert: true, new: true, setDefaultsOnInsert: true }
    );
    return doc._id.toString();
  } catch (err) {
    console.error('[MongoDB] saveCanvasDesign failed:', err);
    return null;
  }
}

// Retrieve a canvas design by orderId
export async function getCanvasDesign(orderId: string): Promise<object | null> {
  if (mongoose.connection.readyState < 1) return null;

  try {
    const doc = await CanvasDesign.findOne({ orderId }).lean();
    return doc ? (doc as unknown as { canvasJson: object }).canvasJson : null;
  } catch {
    return null;
  }
}
