export function secondsRemaining(expires, now = Date.now()) {
  const difference = Date.parse(expires) - now;
  return Number.isFinite(difference) ? Math.max(0, Math.ceil(difference / 1000)) : 0;
}

export function stopCamera(stream, controls) {
  try {
    controls?.stop();
  } finally {
    stream?.getTracks().forEach(track => track.stop());
  }
}

export function verificationMessage(status, message) {
  if (status === 409 && message === 'Pickup credential expired.') return 'Credential expired. Ask the student to regenerate it.';
  return ({
    400: 'Incorrect pickup credential.',
    409: 'Credential unavailable or parcel already collected.',
    429: 'Verification is temporarily locked.',
    422: 'Enter a valid pickup credential.',
    403: 'You cannot verify this parcel.',
  })[status] || 'Unable to verify pickup. Refresh the parcel before trying again.';
}
