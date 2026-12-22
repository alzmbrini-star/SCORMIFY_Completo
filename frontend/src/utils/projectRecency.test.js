import { compareProjectsByActivity, projectActivityMs } from './projectRecency';

test('saving an older course moves it above a newer course on return to the panel', () => {
  const older = { id: 'older', createdAt: '2026-11-01T09:00:00Z', updatedAt: '2026-11-01T09:00:00Z' };
  const newer = { id: 'newer', createdAt: '2026-12-01T09:00:00Z' };
  expect([older, newer].sort(compareProjectsByActivity).map(p => p.id)).toEqual(['newer', 'older']);

  const saved = { ...older, updatedAt: '2026-12-22T10:00:00Z' };
  expect([newer, saved].sort(compareProjectsByActivity).map(p => p.id)).toEqual(['older', 'newer']);
  expect(saved.createdAt).toBe(older.createdAt);
});

test('legacy courses fall back to creation date and ties have a stable order', () => {
  const dated = { id: 'a', createdAt: '2026-12-05T13:00:00Z', updatedAt: 'invalid' };
  const sameTime = { id: 'b', updatedAt: '2026-12-05T10:00:00-03:00' };
  const undated = { id: 'undated', updatedAt: null };
  expect(projectActivityMs(dated)).toBe(Date.parse(dated.createdAt));
  expect([undated, sameTime, dated].sort(compareProjectsByActivity)).toEqual([dated, sameTime, undated]);
});
