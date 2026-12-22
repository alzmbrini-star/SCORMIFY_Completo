import React, { act } from 'react';
import { createRoot } from 'react-dom/client';
import { authFetch } from '../contexts/AuthContext';
import { HeygenAvatarThumbnail } from './HeygenAvatarThumbnail';

jest.mock('../contexts/AuthContext', () => ({ authFetch: jest.fn() }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const avatar = {
  avatar_id: 'look1',
  avatar_name: 'Abigail',
  preview_image_url: 'https://files2.heygen.ai/avatar/old.webp',
};
const replacement = 'https://files.heygen.ai/avatar/updated.webp?fresh=1';
let container;
let root;
const originalObserver = global.IntersectionObserver;

beforeEach(() => {
  authFetch.mockReset();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  global.IntersectionObserver = originalObserver;
});

const render = (props = {}) => act(async () => root.render(
  <HeygenAvatarThumbnail avatar={avatar} {...props} />
));
const failImage = () => act(async () => container.querySelector('img').dispatchEvent(new Event('error')));

test('an unselected broken image shows a fallback without sending a lookup', async () => {
  await render();
  expect(container.querySelector('img').loading || container.querySelector('img').getAttribute('loading')).toBe('lazy');
  await failImage();
  expect(container.querySelector('img')).toBeNull();
  expect(container.querySelector('[role=img]').getAttribute('aria-label')).toMatch(/Miniatura indisponível.*Abigail/);
  expect(authFetch).not.toHaveBeenCalled();
});

test('the selected look can recover once from a different official URL', async () => {
  authFetch.mockResolvedValue({ ok: true, json: async () => ({ preview_image_url: replacement }) });
  await render({ recover: true });
  await failImage();
  expect(authFetch).toHaveBeenCalledTimes(1);
  expect(authFetch.mock.calls[0][0]).toMatch(/\/api\/heygen\/avatars\/look1\/thumbnail$/);
  expect(container.querySelector('img').src).toBe(replacement);
  await failImage();
  expect(container.textContent).toContain('Miniatura indisponível');
  expect(authFetch).toHaveBeenCalledTimes(1);
});

test('missing image or an unchanged provider URL leaves a labeled fallback', async () => {
  authFetch.mockResolvedValue({ ok: true, json: async () => ({ preview_image_url: avatar.preview_image_url }) });
  await render({ recover: true });
  await failImage();
  expect(container.querySelector('img')).toBeNull();
  await render({ avatar: { ...avatar, preview_image_url: null } });
  expect(container.textContent).toContain('Miniatura indisponível');
  expect(authFetch).toHaveBeenCalledTimes(1);
});

function trackVisibility() {
  const observers = [];
  global.IntersectionObserver = class {
    constructor(callback) {
      this.update = fraction => callback([{
        isIntersecting: fraction > 0, intersectionRatio: fraction,
      }]);
      observers.push(this);
    }
    observe() {}
    disconnect() {}
  };
  return observers;
}

test('a visible broken thumbnail can load without selecting the avatar', async () => {
  const observers = trackVisibility();
  authFetch.mockResolvedValue({ ok: true, json: async () => ({ preview_image_url: replacement }) });
  await render({ recoverWhenVisible: true });
  expect(observers).toHaveLength(0);
  await failImage();
  expect(observers).toHaveLength(1);
  await act(async () => observers[0].update(0.10));
  expect(authFetch).not.toHaveBeenCalled();
  await act(async () => observers[0].update(1));
  expect(authFetch).toHaveBeenCalledTimes(1);
  expect(container.querySelector('img').src).toBe(replacement);
});

test('only two thumbnail lookups run at once and queued offscreen cards are skipped', async () => {
  const observers = trackVisibility();
  const resolvers = [];
  authFetch.mockImplementation(() => new Promise(resolve => resolvers.push(resolve)));
  await act(async () => root.render([0, 1, 2, 3].map(i => (
    <HeygenAvatarThumbnail key={i} recoverWhenVisible
      avatar={{ ...avatar, avatar_id: `look-${i}`, preview_image_url: null }} />
  ))));
  expect(authFetch).not.toHaveBeenCalled();

  await act(async () => observers.forEach(observer => observer.update(1)));
  expect(authFetch).toHaveBeenCalledTimes(2);
  await act(async () => observers[2].update(0));
  await act(async () => resolvers[0]({ ok: false }));
  expect(authFetch).toHaveBeenCalledTimes(3);
  expect(authFetch.mock.calls[2][0]).toMatch(/\/look-3\/thumbnail$/);
  await act(async () => resolvers.slice(1).forEach(resolve => resolve({ ok: false })));
  expect(authFetch).toHaveBeenCalledTimes(3);
});
