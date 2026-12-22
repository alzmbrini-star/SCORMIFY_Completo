import { DEFAULT_BACKGROUND_REMOVAL, removeColorBackground, sampleBackgroundColor } from './removeColorBackground';
import { resolveSlideAssetUrl } from './htmlAssetUrls';

const pixel = (data, width, x, y) => data.slice(4 * (y * width + x), 4 * (y * width + x + 1));
const cream = [249, 244, 225, 255];
const ink = [29, 59, 32, 255];
const color = {r: cream[0], g: cream[1], b: cream[2]};

function fixture(width, height, value) {
  return {
    width, height,
    data: new Uint8ClampedArray(Array.from({length: width * height}, (_, index) =>
      value(index % width, Math.floor(index / width))).flat()),
  };
}

test('edge-connected removal keeps enclosed cream details and leaves the original raster untouched', () => {
  const before = fixture(7, 7, (x, y) => {
    const d = Math.max(Math.abs(x - 3), Math.abs(y - 3));
    return d === 1 ? ink : cream;
  });
  const copy = before.data.slice();
  const result = removeColorBackground(before, color, DEFAULT_BACKGROUND_REMOVAL);
  expect(sampleBackgroundColor(before)).toEqual(color);
  expect(pixel(result.pixels, 7, 0, 0)[3]).toBe(0);
  expect([...pixel(result.pixels, 7, 3, 3)]).toEqual(cream);
  expect([...pixel(result.pixels, 7, 3, 2)]).toEqual(ink);
  expect(result.changed).toBe(40);
  expect(result.left).toBe(9);
  expect(before.data).toEqual(copy);
});

test('only the explicit all-colour mode removes a matching island', () => {
  const before = fixture(5, 5, (x, y) => x === 2 && y === 2 ? cream : ink);
  const edges = removeColorBackground(before, color, DEFAULT_BACKGROUND_REMOVAL);
  const all = removeColorBackground(before, color, {...DEFAULT_BACKGROUND_REMOVAL, edgesOnly: false});
  expect(edges.changed).toBe(0);
  expect(pixel(all.pixels, 5, 2, 2)[3]).toBe(0);
  expect(all.changed).toBe(1);
});

test('partial feathering does not form a bridge into a matching interior', () => {
  const before = fixture(5, 5, (x, y) =>
    Math.max(Math.abs(x - 2), Math.abs(y - 2)) === 1 ? [240, 244, 225, 200] : cream);
  const result = removeColorBackground(before, color, {tolerance: 0, softness: 10, edgesOnly: true});
  expect(pixel(result.pixels, 5, 1, 2)[3]).toBeLessThan(200);
  expect(pixel(result.pixels, 5, 2, 2)[3]).toBe(255);
});

test('transparent originals stay transparent and an all-background image is detected', () => {
  const solid = fixture(2, 2, () => cream);
  expect(removeColorBackground(solid, color, DEFAULT_BACKGROUND_REMOVAL).left).toBe(0);
  const transparent = fixture(2, 2, () => [249, 244, 225, 0]);
  expect(removeColorBackground(transparent, color, DEFAULT_BACKGROUND_REMOVAL)).toMatchObject({changed: 0, left: 0});
});

test('the preview gets the same Render asset URL as the Editor canvas', () => {
  const api = 'https://backend.example';
  const asset = '/api/projects/p1/assets/image.png?v=3';
  expect(resolveSlideAssetUrl('/api/assets/global.jpg', api)).toBe(api + '/api/assets/global.jpg');
  expect(resolveSlideAssetUrl('https://old.example' + asset, api + '/')).toBe(api + asset);
  expect(resolveSlideAssetUrl('https://old.example/api/whiteboard/file/q.png?v=3', api)).toBe(api + '/api/whiteboard/file/q.png?v=3');
  expect(resolveSlideAssetUrl('https://external.example/real.png', api)).toBe('https://external.example/real.png');
  expect(resolveSlideAssetUrl('data:image/png;base64,YWJj', api)).toBe('data:image/png;base64,YWJj');
});
