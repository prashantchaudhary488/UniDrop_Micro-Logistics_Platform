import assert from 'node:assert/strict';
import test from 'node:test';
import { OCR_UPLOAD_TIMEOUT_MS, scanTransportMessage } from './scanTransport.js';

test('scan budgets allow server processing and upload overhead', () => {
  assert.deepEqual(OCR_UPLOAD_TIMEOUT_MS, { parcel: 60_000, timetable: 135_000 });
  assert.ok(OCR_UPLOAD_TIMEOUT_MS.parcel > 30_000);
  assert.ok(OCR_UPLOAD_TIMEOUT_MS.timetable > 15_000 + 3 * 30_000);
});

test('scan feedback distinguishes deadlines, wake-up, busy and validation', () => {
  assert.match(scanTransportMessage({ code: 'ECONNABORTED' }), /timed out/);
  assert.match(scanTransportMessage({ response: { status: 504 } }), /timed out/);
  assert.match(scanTransportMessage({ response: { status: 503 } }), /starting/);
  assert.match(scanTransportMessage({ code: 'ERR_NETWORK' }), /connection/);
  assert.match(scanTransportMessage({ response: { status: 429 } }), /busy/);
  assert.equal(scanTransportMessage({ response: { status: 422 } }), null);
});
