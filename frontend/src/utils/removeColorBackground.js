// Remove a chosen colour from an RGBA image without changing the source buffer.
export const DEFAULT_BACKGROUND_REMOVAL = {tolerance: 18, softness: 8, edgesOnly: true};

export function sampleBackgroundColor({data, width, height}) {
  const corners = [0, width - 1, (height - 1) * width, width * height - 1]
    .map(index => Array.from(data.subarray(index * 4, index * 4 + 4)))
    .filter(pixel => pixel[3] !== 0);
  if (!corners.length) return {r: 255, g: 255, b: 255};
  const support = (pixel) => corners.filter(other =>
    Math.hypot(pixel[0] - other[0], pixel[1] - other[1], pixel[2] - other[2]) < 32).length;
  const best = corners.reduce((choice, pixel) => support(pixel) > support(choice) ? pixel : choice);
  return {r: best[0], g: best[1], b: best[2]};
}

export function removeColorBackground({data, width, height}, color, {tolerance, softness, edgesOnly}) {
  const total = width * height;
  const pixels = new Uint8ClampedArray(data);
  const cutoff = tolerance * 2.55;
  const limit = (tolerance + softness) * 2.55;
  const cutoffSquared = cutoff * cutoff;
  const limitSquared = limit * limit;
  let changed = 0;
  let left = 0;

  function visit(index) {
    const i = index * 4;
    const alpha = data[i + 3];
    if (!alpha) return true;
    const dr = data[i] - color.r, dg = data[i + 1] - color.g, db = data[i + 2] - color.b;
    const distSquared = dr * dr + dg * dg + db * db;
    if (distSquared <= cutoffSquared) {
      pixels[i + 3] = 0;
      changed++;
      return true;
    }
    // Partially fade the adjacent edge, but never flood through it.
    if (distSquared < limitSquared) {
      const nextAlpha = Math.round(alpha * (Math.sqrt(distSquared) - cutoff) / (limit - cutoff));
      pixels[i + 3] = nextAlpha;
      if (nextAlpha !== alpha) changed++;
    }
    return false;
  }

  if (edgesOnly) {
    const seen = new Uint8Array(total);
    const queue = new Uint32Array(total);
    let write = 0;
    const probe = index => {
      if (seen[index]) return;
      seen[index] = 1;
      if (visit(index)) queue[write++] = index;
    };
    for (let x = 0; x < width; x++) {
      probe(x);
      probe((height - 1) * width + x);
    }
    for (let y = 1; y < height - 1; y++) {
      probe(y * width);
      probe(y * width + width - 1);
    }
    for (let read = 0; read < write; read++) {
      const index = queue[read];
      const x = index % width;
      if (x > 0) probe(index - 1);
      if (x < width - 1) probe(index + 1);
      if (index >= width) probe(index - width);
      if (index + width < total) probe(index + width);
    }
  } else {
    for (let index = 0; index < total; index++) visit(index);
  }

  for (let i = 3; i < pixels.length; i += 4) if (pixels[i]) left++;
  return {pixels, width, height, changed, left};
}
