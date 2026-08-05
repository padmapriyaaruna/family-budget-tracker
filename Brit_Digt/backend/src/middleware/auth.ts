import { Request, Response, NextFunction } from 'express';
import jwt from 'jsonwebtoken';

const JWT_SECRET = process.env.JWT_SECRET;
if (!JWT_SECRET) {
  console.warn(
    '[Auth] JWT_SECRET not set — using insecure dev fallback. ' +
    'Set JWT_SECRET in production immediately.'
  );
}
const SECRET = JWT_SECRET ?? 'dev-secret-change-in-production-immediately';

export type UserRole = 'b2c' | 'b2b' | 'admin';

export interface JwtPayload {
  userId: string;
  email:  string;
  role:   UserRole;
  iat?:   number;
  exp?:   number;
}

// Augment Express Request to carry the decoded JWT payload
declare global {
  // eslint-disable-next-line @typescript-eslint/no-namespace
  namespace Express {
    interface Request {
      user?: JwtPayload;
    }
  }
}

// ── Middleware: Require a valid Bearer JWT ─────────────────────────────
export const authenticate = (req: Request, res: Response, next: NextFunction): void => {
  const authHeader = req.headers.authorization;

  if (!authHeader?.startsWith('Bearer ')) {
    res.status(401).json({
      success: false,
      error:   'Missing or malformed Authorization header. Expected: Bearer <token>',
    });
    return;
  }

  const token = authHeader.slice(7);

  try {
    const payload = jwt.verify(token, SECRET) as JwtPayload;
    req.user = payload;
    next();
  } catch {
    res.status(401).json({ success: false, error: 'Token expired or invalid' });
  }
};

// ── Middleware: Require one or more specific roles ─────────────────────
export const requireRole =
  (...roles: UserRole[]) =>
  (req: Request, res: Response, next: NextFunction): void => {
    if (!req.user) {
      res.status(401).json({ success: false, error: 'Unauthenticated' });
      return;
    }
    if (!roles.includes(req.user.role)) {
      res.status(403).json({
        success: false,
        error:   `Insufficient permissions. Required: ${roles.join(' | ')}`,
      });
      return;
    }
    next();
  };

// ── Helper: Issue a signed JWT ─────────────────────────────────────────
// Use this in your login / OAuth callback controllers.
export const signToken = (payload: Omit<JwtPayload, 'iat' | 'exp'>): string =>
  jwt.sign(payload, SECRET, { expiresIn: '7d' });

// ── Helper: Decode without throwing (for optional auth) ───────────────
export const decodeToken = (token: string): JwtPayload | null => {
  try {
    return jwt.verify(token, SECRET) as JwtPayload;
  } catch {
    return null;
  }
};
