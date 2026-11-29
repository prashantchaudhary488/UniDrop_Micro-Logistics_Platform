function seconds(value) {
  const [h, m, s = 0] = (value || '').split(':').map(Number);
  return h * 3600 + m * 60 + s;
}

function same(a, b) {
  return a.day_of_week === b.day_of_week && seconds(a.start_time) === seconds(b.start_time)
    && seconds(a.end_time) === seconds(b.end_time)
    && ['subject_name', 'room_or_lab', 'faculty_name'].every(field => (a[field] || '').trim() === (b[field] || '').trim());
}

export function draftPreview(classes, lectures, mode) {
  let skipped = 0;
  const checked = mode === 'merge' ? [...lectures] : [];
  const errors = classes.map(row => {
    const start = seconds(row.start_time);
    const end = seconds(row.end_time);
    if (!row.subject_name || !Number.isInteger(row.day_of_week) || row.day_of_week < 1 || row.day_of_week > 7
        || !Number.isFinite(start) || !Number.isFinite(end) || end <= start) return 'Enter subject, weekday and a valid time range.';
    if (mode === 'merge' && checked.some(other => same(row, other))) {
      skipped++;
      return '';
    }
    if (checked.some(other => row.day_of_week === other.day_of_week
       && start < seconds(other.end_time) && end > seconds(other.start_time))) return 'Overlaps another class.';
    checked.push(row);
    return '';
  });
  return { errors, skipped };
}
