// Small top-down car icons drawn on a canvas (pointing north, rotated on the
// map by bearing). Returns ImageData for map.addImage, or null without canvas.

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

export function drawCar({ body, glass = 'rgba(15,23,42,0.75)', outline = 'rgba(255,255,255,0.95)', scale = 1, pixelRatio = 2 }) {
  if (typeof document === 'undefined') return null;
  const W = Math.round(30 * scale);
  const H = Math.round(44 * scale);
  const canvas = document.createElement('canvas');
  canvas.width = W * pixelRatio;
  canvas.height = H * pixelRatio;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.scale(pixelRatio, pixelRatio);
  const bw = 13 * scale;
  const bh = 26 * scale;
  const x = (W - bw) / 2;
  const y = (H - bh) / 2;

  // soft shadow
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,0.35)';
  ctx.shadowBlur = 5 * scale;
  ctx.shadowOffsetY = 2 * scale;
  roundRect(ctx, x, y, bw, bh, 4.4 * scale);
  ctx.fillStyle = body;
  ctx.fill();
  ctx.restore();

  if (outline) {
    roundRect(ctx, x, y, bw, bh, 4.4 * scale);
    ctx.lineWidth = 1.5 * scale;
    ctx.strokeStyle = outline;
    ctx.stroke();
  }
  // windscreen (front = top), rear window, roof sheen
  ctx.fillStyle = glass;
  roundRect(ctx, x + 2 * scale, y + 5.4 * scale, bw - 4 * scale, 5 * scale, 1.8 * scale);
  ctx.fill();
  roundRect(ctx, x + 2.3 * scale, y + bh - 6.6 * scale, bw - 4.6 * scale, 3.2 * scale, 1.4 * scale);
  ctx.fill();
  ctx.fillStyle = 'rgba(255,255,255,0.14)';
  roundRect(ctx, x + 2.4 * scale, y + 11.6 * scale, bw - 4.8 * scale, 7.4 * scale, 1.6 * scale);
  ctx.fill();
  // headlights
  ctx.fillStyle = 'rgba(255,250,220,0.95)';
  ctx.fillRect(x + 1.6 * scale, y + 0.9 * scale, 2.4 * scale, 1.3 * scale);
  ctx.fillRect(x + bw - 4 * scale, y + 0.9 * scale, 2.4 * scale, 1.3 * scale);
  return { image: ctx.getImageData(0, 0, canvas.width, canvas.height), pixelRatio };
}

export const CAR_ICONS = {
  'car-neutral': { body: '#111111', glass: 'rgba(120,130,145,0.9)' },
  'car-self': { body: '#0A0A0A', glass: 'rgba(16,185,129,0.95)', outline: '#ffffff' },
  'car-0': { body: '#3B82F6', glass: 'rgba(15,35,80,0.75)' },
  'car-1': { body: '#F97316', glass: 'rgba(80,30,5,0.7)' },
  'car-2': { body: '#8B5CF6', glass: 'rgba(40,20,80,0.75)' },
};

export function addCarImages(map) {
  for (const [id, spec] of Object.entries(CAR_ICONS)) {
    if (map.hasImage?.(id)) continue;
    const img = drawCar(spec);
    if (img) map.addImage(id, img.image, { pixelRatio: img.pixelRatio });
  }
}
