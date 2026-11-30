export const AUTH_TIMEOUT_MS = 30_000;

export function loginError(error) {
  const status = error.response?.status;
  if (status === 504 || ['ECONNABORTED', 'ETIMEDOUT'].includes(error.code)) {
    return 'Sign-in timed out. If the server is waking up, wait a moment and try again.';
  }
  if (!error.response) return 'Could not reach UniDrop. Check your connection and try again.';
  if (status === 401) return 'Invalid email or password.';
  if (status >= 500 || status === 429) return 'Sign-in is temporarily unavailable. The server may be waking up. Try again shortly.';
  return 'Sign-in failed. Check your details and try again.';
}
