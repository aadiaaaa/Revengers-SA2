import { useMemo } from 'react';

interface WatermarkOverlayProps {
  watermark?: {
    token_code: string;
    payload_hex: string;
    tile_grid: number[][];
  };
}

/**
 * Low-visibility session-bound spatial ECC watermark tiled over the candidate
 * examination surface (pointer-events-none, non-blocking, zero personal PII).
 */
export function WatermarkOverlay({ watermark }: WatermarkOverlayProps) {
  const tileDataUrl = useMemo(() => {
    const grid = watermark?.tile_grid;
    if (!grid || grid.length === 0) return null;
    const cell = 4;
    const size = grid.length * cell;
    let rects = '';
    for (let r = 0; r < grid.length; r += 1) {
      for (let c = 0; c < grid[r].length; c += 1) {
        if (grid[r][c] === 1) {
          rects += `<rect x="${c * cell}" y="${r * cell}" width="${cell}" height="${cell}" fill="#000000" fill-opacity="0.032"/>`;
        }
      }
    }
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${size} ${size}">${rects}</svg>`;
    return `url("data:image/svg+xml;utf8,${encodeURIComponent(svg)}")`;
  }, [watermark?.tile_grid]);

  if (!tileDataUrl || !watermark) return null;

  return (
    <div
      aria-hidden="true"
      data-watermark-token={watermark.token_code}
      className="pointer-events-none fixed inset-0 z-10 select-none"
      style={{
        backgroundImage: tileDataUrl,
        backgroundRepeat: 'repeat',
      }}
    />
  );
}
