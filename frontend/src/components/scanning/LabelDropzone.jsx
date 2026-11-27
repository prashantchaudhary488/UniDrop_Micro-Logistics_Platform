import React, { useState, useRef, useEffect } from 'react';
import { UploadCloud, Camera, X, Image as ImageIcon, AlertCircle, RefreshCw } from 'lucide-react';

/**
 * Reusable Drag-and-Drop and Camera Capture Component for Parcel Shipping Labels.
 *
 * @param {Object} props
 * @param {File|null} props.selectedFile - Currently selected image file
 * @param {Function} props.onFileSelect - Callback when a file is selected or captured
 * @param {Function} props.onReset - Callback to clear selected image
 * @param {boolean} props.disabled - Disables input controls during scanning
 */
export default function LabelDropzone({
  selectedFile,
  onFileSelect,
  onReset,
  disabled = false,
}) {
  const [isDragging, setIsDragging] = useState(false);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [cameraActive, setCameraActive] = useState(false);
  const [cameraError, setCameraError] = useState(null);

  const fileInputRef = useRef(null);
  const videoRef = useRef(null);
  const streamRef = useRef(null);

  // Generate image preview URL when file changes
  useEffect(() => {
    if (!selectedFile) {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(selectedFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [selectedFile]);

  // Clean up camera stream on unmount
  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, []);

  const handleDragOver = (e) => {
    e.preventDefault();
    if (!disabled) setIsDragging(true);
  };

  const handleDragLeave = (e) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const validateAndSelectFile = (file) => {
    if (!file) return;

    // Check mime type
    const validTypes = ['image/jpeg', 'image/png', 'image/webp'];
    if (!validTypes.includes(file.type)) {
      alert('Unsupported file format. Please upload a JPEG, PNG, or WebP image.');
      return;
    }

    // Check size limit (10MB max)
    if (file.size > 10 * 1024 * 1024) {
      alert('File size exceeds the 10MB limit. Please upload a smaller image.');
      return;
    }

    stopCamera();
    onFileSelect(file);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setIsDragging(false);
    if (disabled) return;

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      validateAndSelectFile(e.dataTransfer.files[0]);
    }
  };

  const handleFileInputChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      validateAndSelectFile(e.target.files[0]);
    }
  };

  const startCamera = async () => {
    setCameraError(null);
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        throw new Error('Camera access is not supported by your browser.');
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      setCameraActive(true);
    } catch (err) {
      console.warn('Camera access failed:', err);
      setCameraError(
        err.name === 'NotAllowedError' || err.name === 'PermissionDeniedError'
          ? 'Camera permission was denied. Please allow camera access in your browser or upload an image file instead.'
          : 'Unable to start camera stream. Please use standard file upload.'
      );
      setCameraActive(false);
    }
  };

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    setCameraActive(false);
  };

  const capturePhoto = () => {
    if (!videoRef.current) return;
    const video = videoRef.current;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 720;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);

    canvas.toBlob((blob) => {
      if (!blob) return;
      const file = new File([blob], `label-capture-${Date.now()}.png`, { type: 'image/png' });
      stopCamera();
      onFileSelect(file);
    }, 'image/png');
  };

  return (
    <div className="w-full space-y-4">
      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        onChange={handleFileInputChange}
        disabled={disabled}
        className="hidden"
      />

      {/* Camera Error Alert */}
      {cameraError && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs flex items-start gap-2.5">
          <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <div className="flex-1">
            <span className="font-semibold">Camera Access Notice:</span> {cameraError}
          </div>
          <button
            type="button"
            onClick={() => setCameraError(null)}
            className="text-amber-500 hover:text-amber-800"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Camera Live Stream View */}
      {cameraActive ? (
        <div className="relative rounded-2xl overflow-hidden bg-slate-900 border border-slate-700 shadow-inner flex flex-col items-center justify-center min-h-[320px]">
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            className="w-full h-auto max-h-[380px] object-contain"
          />
          <div className="absolute top-3 right-3">
            <button
              type="button"
              onClick={stopCamera}
              className="p-1.5 rounded-full bg-slate-900/70 text-white hover:bg-slate-900 transition-colors"
              title="Close camera"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <div className="absolute bottom-4 flex items-center gap-3">
            <button
              type="button"
              onClick={capturePhoto}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-brand-600 hover:bg-brand-500 text-white text-xs font-bold shadow-lg transition-transform active:scale-95"
            >
              <Camera className="w-4 h-4" />
              <span>Capture Label</span>
            </button>
            <button
              type="button"
              onClick={stopCamera}
              className="px-3.5 py-2.5 rounded-xl bg-slate-800/80 hover:bg-slate-700 text-slate-200 text-xs font-medium backdrop-blur transition-colors"
            >
              Cancel
            </button>
          </div>
        </div>
      ) : previewUrl ? (
        /* Image Preview Box */
        <div className="relative rounded-2xl bg-white border border-slate-200 p-4 shadow-sm space-y-3">
          <div className="relative rounded-xl overflow-hidden bg-slate-100 flex items-center justify-center max-h-[340px]">
            <img
              src={previewUrl}
              alt="Parcel Shipping Label Preview"
              className="w-full h-auto max-h-[320px] object-contain"
            />
            {!disabled && (
              <button
                type="button"
                onClick={onReset}
                title="Remove image and select another"
                className="absolute top-2.5 right-2.5 p-1.5 rounded-lg bg-slate-900/70 hover:bg-slate-900 text-white transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>
          <div className="flex items-center justify-between text-xs text-slate-500 px-1 font-medium">
            <div className="flex items-center gap-1.5 truncate max-w-[280px]">
              <ImageIcon className="w-3.5 h-3.5 text-brand-600 shrink-0" />
              <span className="truncate">{selectedFile.name}</span>
            </div>
            <span>{(selectedFile.size / 1024).toFixed(1)} KB</span>
          </div>
        </div>
      ) : (
        /* Empty Drag and Drop Area */
        <div
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          onClick={() => !disabled && fileInputRef.current?.click()}
          className={`relative border-2 border-dashed rounded-2xl p-8 flex flex-col items-center justify-center text-center cursor-pointer transition-all ${
            isDragging
              ? 'border-brand-500 bg-brand-50/70 scale-[1.01]'
              : 'border-slate-300 hover:border-brand-400 bg-slate-50/60 hover:bg-white'
          } ${disabled ? 'opacity-50 cursor-not-allowed' : ''}`}
        >
          <div className="w-14 h-14 rounded-2xl bg-brand-100/70 text-brand-600 flex items-center justify-center mb-3 shadow-sm">
            <UploadCloud className="w-7 h-7" />
          </div>
          <h4 className="text-sm font-bold text-slate-800">
            Drop parcel shipping label here
          </h4>
          <p className="text-xs text-slate-500 mt-1 max-w-xs leading-relaxed">
            Drag & drop high-resolution label image, or browse from your device (PNG, JPEG, WebP up to 10MB)
          </p>

          <div className="flex items-center gap-3 mt-4 pt-2" onClick={(e) => e.stopPropagation()}>
            <button
              type="button"
              disabled={disabled}
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-white border border-slate-200 text-slate-700 hover:text-brand-600 hover:border-brand-300 text-xs font-semibold shadow-sm transition-all"
            >
              <ImageIcon className="w-3.5 h-3.5 text-slate-400" />
              <span>Browse File</span>
            </button>
            <span className="text-xs text-slate-400 font-medium">or</span>
            <button
              type="button"
              disabled={disabled}
              onClick={startCamera}
              className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl bg-sky-50 border border-sky-200 text-sky-700 hover:bg-sky-100 text-xs font-semibold transition-all"
            >
              <Camera className="w-3.5 h-3.5 text-sky-600" />
              <span>Use Camera</span>
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
