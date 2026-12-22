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

beforeEach(() => {
  authFetch.mockReset();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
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
