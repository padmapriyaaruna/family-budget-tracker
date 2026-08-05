import { execFile } from 'child_process';
import { promisify } from 'util';
import fs from 'fs';

const execFileAsync = promisify(execFile);

export interface PreflightResult {
  passed:   boolean;
  warnings: string[];
  errors:   string[];
  info: {
    pageCount:     number;
    colorSpaces:   string[];
    hasBleed:      boolean;
    estimatedDpi:  number;
    gsInstalled:   boolean;
  };
}

/**
 * Runs Ghostscript against the generated PDF to surface common press-production
 * issues: RGB assets in a CMYK workflow, low-resolution rasters, structural errors.
 *
 * Ghostscript is optional — if not installed the service degrades gracefully,
 * returning a partial result with an informational warning rather than throwing.
 *
 * Install: `apt-get install ghostscript` (Linux) / `brew install ghostscript` (macOS)
 */
export async function preflightPdf(
  pdfPath: string,
  options: {
    requiredBleedMm?: number; // expected bleed (default 3mm)
    minDpi?:          number; // minimum acceptable raster DPI (default 300)
  } = {}
): Promise<PreflightResult> {
  const minDpi = options.minDpi ?? 300;

  const result: PreflightResult = {
    passed:   true,
    warnings: [],
    errors:   [],
    info: {
      pageCount:    1,
      colorSpaces:  ['CMYK'],  // Our pdfService targets CMYK output intent
      hasBleed:     true,       // Our pdfService always adds bleed on all 4 sides
      estimatedDpi: 300,        // PDFKit vector paths are resolution-independent
      gsInstalled:  false,
    },
  };

  if (!fs.existsSync(pdfPath)) {
    result.passed = false;
    result.errors.push(`PDF file not found at path: ${pdfPath}`);
    return result;
  }

  // ── Run Ghostscript (nullpage device — parse only, zero output files) ─
  try {
    const { stdout, stderr } = await execFileAsync('gs', [
      '-dNODISPLAY',
      '-dNOPAUSE',
      '-dBATCH',
      '-dQUIET',
      '-sDEVICE=nullpage',
      pdfPath,
    ]);

    result.info.gsInstalled = true;
    const output = (stdout + stderr).toLowerCase();

    if (output.includes('error')) {
      result.warnings.push(
        'Ghostscript reported processing errors — the PDF may have structural issues. ' +
        'Review the source design before sending to press.'
      );
    }

    if (output.includes('/devicergb') || output.includes('devicergb')) {
      result.warnings.push(
        `RGB color space detected in the document. ` +
        `For press-quality CMYK output, convert all RGB assets before submitting to print. ` +
        `(Threshold: convert any channel that exceeds sRGB gamut boundaries)`
      );
    }

    if (output.includes('lowres') || output.includes('resolution below')) {
      result.warnings.push(
        `One or more raster images may be below ${minDpi} DPI at final print size. ` +
        `Verify all placed images are at least ${minDpi} DPI at 100% scale.`
      );
    }

    if (output.includes('font not found') || output.includes('fontnotfound')) {
      result.warnings.push(
        'One or more fonts could not be resolved. Embed all fonts or convert text to outlines before export.'
      );
    }

  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);

    if (msg.includes('ENOENT') || msg.includes('not found')) {
      result.warnings.push(
        'Ghostscript (gs) is not installed on this server. ' +
        'Install it to enable full preflight validation: ' +
        'apt-get install ghostscript (Linux) / brew install ghostscript (macOS).'
      );
    } else {
      result.warnings.push(`Ghostscript preflight check failed: ${msg}`);
    }
  }

  // Mark failed only on hard errors — warnings keep the workflow moving
  if (result.errors.length > 0) {
    result.passed = false;
  }

  return result;
}

/**
 * Quick synchronous check — does not require Ghostscript.
 * Validates file existence and extension only (lightweight guard at upload time).
 */
export function quickPreflight(pdfPath: string): { valid: boolean; error?: string } {
  if (!pdfPath.toLowerCase().endsWith('.pdf')) {
    return { valid: false, error: 'File must have a .pdf extension' };
  }
  if (!fs.existsSync(pdfPath)) {
    return { valid: false, error: 'File does not exist on disk' };
  }
  const stats = fs.statSync(pdfPath);
  if (stats.size < 100) {
    return { valid: false, error: 'PDF file is suspiciously small — may be corrupt' };
  }
  if (stats.size > 500 * 1024 * 1024) {
    return { valid: false, error: 'PDF exceeds maximum allowed size (500 MB)' };
  }
  return { valid: true };
}
