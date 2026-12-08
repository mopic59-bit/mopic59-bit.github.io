// Shared read of revision/status.json for the status panel, hero card and annex table view.
export const revisionStatus = fetch('revision/status.json', {cache: 'no-store'})
  .then(r => { if (!r.ok) throw Error('상태 파일 HTTP ' + r.status); return r.json(); });

export const todayKST = (now = new Date()) =>
  new Intl.DateTimeFormat('en-CA', {timeZone: 'Asia/Seoul'}).format(now);

// A detected governing notice that has not been applied to this site's data.
export function unappliedNotice(s, now = new Date()) {
  const o = s?.observed;
  if (s?.revisionState !== 'pending' || !s.pending || s.pending.governingChange === false || !o?.notice) return null;
  return {...o, inForce: !!o.effectiveDate && o.effectiveDate <= todayKST(now)};
}

// Days since the last check attempt (null when unknown).
export function daysSinceAttempt(s, now = new Date()) {
  const t = Date.parse(s?.lastAttemptAt || '');
  return Number.isFinite(t) ? Math.floor((now - t) / 86400000) : null;
}

// "[별첨 2]" and "별첨 2" compare equal.
export const sectionKey = a => String(a || '').replace(/[\[\]\s]/g, '');
export const touchesSection = (notice, annex) =>
  !!notice && (notice.changedSections || []).some(x => sectionKey(x) === sectionKey(annex));
