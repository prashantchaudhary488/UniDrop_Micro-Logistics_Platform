import api from './api';
export const loadAnalytics = (params, signal) => api.get('/v1/admin/analytics', { params, signal }).then(r => r.data);
export const loadDirectory = (kind, params, signal) => api.get('/v1/admin/directory/' + kind, { params, signal }).then(r => r.data);
export const saveDirectory = (kind, id, data, signal) => api.patch('/v1/admin/directory/' + kind + '/' + id, data, { signal });
export async function exportReport(report, params) {
  const { data } = await api.get('/v1/admin/reports/' + report + '.csv', { params, responseType: 'blob' });
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = report + '.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
