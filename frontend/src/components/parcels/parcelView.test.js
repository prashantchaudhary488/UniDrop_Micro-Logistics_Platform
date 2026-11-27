import assert from 'node:assert/strict';
import test from 'node:test';
import { makeStatusUpdate, parcelError, parcelEvents, shelfLabel } from './parcelView.js';

const parcel = {
  status: 'verified',
  shelf_location: 'A-12',
  allowed_status_transitions: ['ready_for_pickup', 'exception'],
};

test('staff updates include the expected server status and normalized fields', () => {
  assert.deepEqual(makeStatusUpdate(parcel, {
    status: 'exception', reason: ' Inspect parcel ', shelf: ' B-9 ', exception: ' Label damaged ',
  }), {
    new_status: 'exception', expected_status: 'verified', reason: 'Inspect parcel',
    shelf_location: 'B-9', exception_reason: 'Label damaged',
  });
});

test('unsupported transitions and short reasons cannot produce updates', () => {
  const fields = { status: 'collected', reason: 'Shelf assigned', shelf: '', exception: '' };
  assert.equal(makeStatusUpdate(parcel, fields), null);
  assert.equal(makeStatusUpdate(parcel, { ...fields, status: 'ready_for_pickup', reason: '  x ' }), null);
  assert.equal(makeStatusUpdate({ status: 'verified' }, { ...fields, status: 'ready_for_pickup' }), null);
});

test('non-exception updates omit an old exception reason and retain an unedited shelf', () => {
  assert.deepEqual(makeStatusUpdate(parcel, {
    status: 'ready_for_pickup', reason: 'Shelf ready', shelf: '', exception: 'Old draft',
  }), {
    new_status: 'ready_for_pickup', expected_status: 'verified', reason: 'Shelf ready',
    shelf_location: null, exception_reason: null,
  });
});

test('the student shelf display appears only for pickup-ready parcels', () => {
  assert.equal(shelfLabel(parcel, 'student'), '—');
  assert.equal(shelfLabel(parcel, 'staff'), 'A-12');
  assert.equal(shelfLabel({ ...parcel, status: 'ready_for_pickup' }, 'student'), 'A-12');
});

test('the timeline uses only timestamps returned by the API', () => {
  assert.deepEqual(parcelEvents({ status: 'collected', received_at: '2026-11-25T09:00:00Z', updated_at: 'invalid' }), [
    { label: 'Received at hub', timestamp: '2026-11-25T09:00:00Z' },
  ]);
  assert.deepEqual(parcelEvents({ status: 'delivered' }), []);
});

test('parcel errors never surface raw server details', () => {
  const error = { response: { status: 502, data: { error: { message: 'private data' } } } };
  assert.equal(parcelError(error, 'Could not load parcels.'), 'Could not load parcels.');
  assert.match(parcelError({ response: { status: 403 } }), /access/);
});
