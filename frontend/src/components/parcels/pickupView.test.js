import { test } from 'node:test';
import assert from 'node:assert/strict';
import { secondsRemaining, stopCamera, verificationMessage } from './pickupView.js';

test('expiry countdown rounds up and clears expired or missing credentials', () => {
  const now = Date.parse('2026-11-25T00:00:00Z');
  assert.equal(secondsRemaining('2026-11-25T00:00:04.100Z', now), 5);
  assert.equal(secondsRemaining('2026-11-25T00:00:00Z', now), 0);
  assert.equal(secondsRemaining(null, now), 0);
});

test('camera cleanup stops every track even if scanner cleanup throws', () => {
  let stops = 0;
  const stream = { getTracks: () => [{ stop: () => stops++ }, { stop: () => stops++ }] };
  assert.throws(() => stopCamera(stream, { stop() { throw Error('cleanup'); } }));
  assert.equal(stops, 2);
});

test('verification errors provide safe expiry and manual-entry guidance', () => {
  assert.match(verificationMessage(409, 'Pickup credential expired.'), /expired/);
  assert.match(verificationMessage(422), /valid pickup credential/);
  assert.doesNotMatch(verificationMessage(500, 'private-data'), /private-data/);
});
