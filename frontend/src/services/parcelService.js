import apiClient from './api';

export async function listParcels(scope, params, signal) {
  const path = scope === 'student' ? '/v1/parcels/my' : '/v1/parcels';
  const { data } = await apiClient.get(path, { params, signal });
  return data;
}

export async function getParcel(id, signal) {
  const { data } = await apiClient.get(`/v1/parcels/${encodeURIComponent(id)}`, { signal });
  return data;
}

export async function updateParcelStatus(id, payload, signal) {
  const { data } = await apiClient.patch(`/v1/parcels/${encodeURIComponent(id)}/status`, payload, { signal });
  return data;
}
