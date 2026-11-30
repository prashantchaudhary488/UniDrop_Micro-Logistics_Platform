export const OCR_UPLOAD_TIMEOUT_MS = {
  parcel: 60_000,
  timetable: 135_000,
};

export function scanTransportMessage(error) {
  const status = error.response?.status;
  if (status === 504 || ['ECONNABORTED', 'ETIMEDOUT'].includes(error.code)) {
    return 'Scanning timed out. Wait for the server to finish, then try again.';
  }
  if ([502, 503].includes(status) || !error.response) {
    return 'The scanning service may still be starting or temporarily unavailable. Check the connection and try again shortly.';
  }
  if (status === 429) return 'Scanning is busy. Try again shortly.';
  return null;
}
