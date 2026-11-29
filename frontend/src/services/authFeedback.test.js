import assert from 'node:assert/strict';
import test from 'node:test';
import { AUTH_TIMEOUT_MS, loginError } from './authFeedback.js';

test('login timeout has margin above the server deadline', () => {
  assert.equal(AUTH_TIMEOUT_MS, 30_000);
});
for (const [error, pattern] of [
  [{ code: 'ECONNABORTED' }, /timed out/],
  [{ response: { status: 504 } }, /timed out/],
  [{ code: 'ERR_NETWORK' }, /Check your connection/],
  [{ response: { status: 401 } }, /Invalid email or password/],
  [{ response: { status: 503, data: 'private' } }, /temporarily unavailable/],
]) {
  test('safe sign-in message: ' + pattern.source, () => {
    assert.match(loginError(error), pattern);
    assert.doesNotMatch(loginError(error), /private/);
  });
}
