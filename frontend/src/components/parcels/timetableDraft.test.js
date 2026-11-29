import test from 'node:test';
import assert from 'node:assert/strict';
import { draftPreview } from './timetableDraft.js';

const first = { day_of_week: 1, subject_name: 'Synthetic', start_time: '09:00:00', end_time: '10:00:00' };
const next = { ...first, start_time: '10:00', end_time: '11:00' };

test('merge skips exact duplicates, accepts adjacency and flags overlapping edits', () => {
  const overlap = { ...next, start_time: '09:30' };
  assert.deepEqual(draftPreview([first, next, overlap], [first], 'merge'), {
    errors: ['', '', 'Overlaps another class.'], skipped: 1,
  });
});

test('replacement allows reusing existing time slots and flags incomplete drafts', () => {
  const incomplete = { ...next, subject_name: '', day_of_week: null };
  assert.deepEqual(draftPreview([first, incomplete], [first], 'replace'), {
    errors: ['', 'Enter subject, weekday and a valid time range.'], skipped: 0,
  });
});
