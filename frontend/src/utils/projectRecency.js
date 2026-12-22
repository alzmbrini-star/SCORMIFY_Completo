// Invalid or missing timestamps never outrank a valid course date.
export const projectDateMs = (date) => {
  if (!date) return 0;
  const ms = typeof date === 'number' ? date : Date.parse(date);
  return Number.isFinite(ms) ? ms : 0;
};

export const projectActivityMs = (project) => (
  projectDateMs(project.updatedAt) || projectDateMs(project.createdAt)
);

export const compareProjectsByActivity = (a, b) => (
  projectActivityMs(b) - projectActivityMs(a) || String(a.id).localeCompare(String(b.id))
);
