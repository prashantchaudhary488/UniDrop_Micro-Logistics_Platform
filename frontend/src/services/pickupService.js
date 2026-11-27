import api from './api';

export const issueCredentials = (id, signal) => api.post(`/v1/verification/credential/${id}`, null, { signal });
export const verifyCredential = (parcel_id, method, value, signal) => api.post(
  `/v1/verification/${method === 'qr' ? 'verify-qr' : 'verify'}`,
  method === 'qr' ? { parcel_id, qr_token: value } : { parcel_id, otp: value }, { signal },
);
export const reissueCredential = (id) => api.post(`/v1/verification/reissue/${id}`);
export const notificationHistory = (params, signal) => api.get('/v1/notifications/logs', { params, signal }).then(r => r.data);
export const timetable = (signal) => Promise.all([
  api.get('/v1/students/me/schedule', { signal }),
  api.get('/v1/students/me/schedule/current', { signal }),
]).then(([schedule, availability]) => ({ lectures: schedule.data.lectures, availability: availability.data }));

export function scanCredential(id, frame, signal) {
  const data = new FormData();
  data.append('frame', frame, 'frame.jpg');
  return api.post(`/v1/verification/scan-qr/${id}`, data, {
    signal, headers: { 'Content-Type': undefined },
  });
}
