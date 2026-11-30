/**
 * OCR & Parcel Scanning API Service (Phase 3E/3F).
 */

import apiClient from './api';
import { OCR_UPLOAD_TIMEOUT_MS } from './scanTransport';

/**
 * Upload a parcel label image to the FastAPI OCR scanning endpoint.
 *
 * @param {File} imageFile - The image file to scan (PNG, JPEG, WebP)
 * @returns {Promise<Object>} ScanParcelResponse data containing extracted_info and match_result
 */
export const scanParcelLabel = async (imageFile) => {
  const formData = new FormData();
  formData.append('file', imageFile);

  const response = await apiClient.post('/v1/ocr/scan', formData, {
    timeout: OCR_UPLOAD_TIMEOUT_MS.parcel,
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });

  return response.data;
};

/**
 * Register a staff-confirmed parcel into the database (Phase 3G).
 *
 * @param {Object} payload - Confirmed parcel and student data
 * @returns {Promise<Object>} ParcelRegisterResponse with actual parcel_id
 */
export const registerParcel = async (payload) => {
  const response = await apiClient.post('/v1/parcels/register', payload);
  return response.data;
};

export default {
  scanParcelLabel,
  registerParcel,
};
