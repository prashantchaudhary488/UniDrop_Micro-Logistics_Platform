import api from './api';
export const hostelRequest = (id, signal) => api.get(`/v1/hostel/requests/${id}`, { signal }).then(r => r.data);
export const changeHostelRequest = (id, cancel, signal) => api.request({
  url: `/v1/hostel/requests/${id}`, method: cancel ? 'DELETE' : 'PUT', signal,
});
export const hostelOverview = signal => api.get('/v1/hostel/batches', { signal }).then(r => r.data);
export const prepareBatch = (body, signal) => api.post('/v1/hostel/batch', body, { signal });
export const assignRunner = (batch, runner, signal) => api.patch(`/v1/hostel/batches/${batch}/runner`, { runner_id: runner }, { signal });
