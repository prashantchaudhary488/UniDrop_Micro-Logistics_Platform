import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ScanLine,
  CheckCircle2,
  AlertTriangle,
  HelpCircle,
  UserCheck,
  Building,
  Phone,
  FileText,
  Truck,
  RotateCcw,
  Sparkles,
  Info,
  ShieldCheck,
  ArrowRight,
  ArrowLeft,
  AlertCircle,
} from 'lucide-react';
import api from '../../services/api';
import LabelDropzone from '../../components/scanning/LabelDropzone';
import { scanParcelLabel, registerParcel } from '../../services/ocrService';
import { scanTransportMessage } from '../../services/scanTransport';

export default function ParcelScannerPage() {
  const [searchParams] = useSearchParams();
  const [manualRoll, setManualRoll] = useState('');
  const [lookingUp, setLookingUp] = useState(false);
  const [paymentType, setPaymentType] = useState('unknown');
  const [codAmount, setCodAmount] = useState('');
  const [paymentRequested, setPaymentRequested] = useState(false);
  const [selectedFile, setSelectedFile] = useState(null);
  const [isScanning, setIsScanning] = useState(false);
  const [scanResult, setScanResult] = useState(null);
  const [scanError, setScanError] = useState(null);

  // Registration state (Phase 3G)
  const [showConfirmModal, setShowConfirmModal] = useState(false);
  const [isRegistering, setIsRegistering] = useState(false);
  const [registerError, setRegisterError] = useState(null);
  const [registeredParcel, setRegisteredParcel] = useState(null);

  // Editable form state populated from extracted_info
  const [formData, setFormData] = useState({
    recipient_name: '',
    roll_number: '',
    phone_number: '',
    tracking_id: searchParams.get('tracking')?.slice(0, 64) || '',
    courier_company: '',
    delivery_address: '',
    hostel_hint: '',
    room_hint: '',
  });

  // Selected student candidate from ranked list
  const [selectedCandidate, setSelectedCandidate] = useState(null);
  const [match, setMatch] = useState(null);
  const [matchResult, setMatchResult] = useState(null);
  const tracking = formData.tracking_id;
  const recipient = selectedCandidate?.student_id;
  const matchScope = tracking + ':' + (recipient || '');
  const reviewedMatch = match?.scope === matchScope ? match.id : null;

  useEffect(() => {
    setMatch(null);
    if (!scanResult || !recipient || !/^[A-Z0-9_-]{3,64}$/.test(tracking.replace(/\s/g, '').toUpperCase())) return;
    const controller = new AbortController();
    setMatchResult(null);
    api.get('/v1/expected-parcels/staff/matches', {
      params: { tracking, recipient }, signal: controller.signal,
    }).then(({ data }) => {
      if (!controller.signal.aborted) setMatchResult({ scope: matchScope, items: data.items });
    }).catch(() => {
      if (!controller.signal.aborted) setMatchResult({ scope: matchScope, error: true });
    });
    return () => controller.abort();
  }, [scanResult, tracking, recipient, matchScope]);


  async function startManualIntake(event) {
    event.preventDefault();
    if (lookingUp) return;
    setLookingUp(true);
    setScanError(null);
    try {
      const { data } = await api.get('/v1/payments/staff/recipient', { params: { roll: manualRoll.trim() } });
      setFormData(current => ({ ...current, recipient_name: data.full_name, roll_number: data.roll_number }));
      setSelectedCandidate(data);
      setScanResult({ match_result: { candidates: [{ ...data, score: 0, manual: true }], explanation: 'Exact directory match by roll number.' } });
    } catch {
      setScanError('Unable to find the recipient. Check the exact roll number and try again.');
    } finally {
      setLookingUp(false);
    }
  }

  const handleFileSelect = (file) => {
    setSelectedFile(file);
    setScanResult(null);
    setScanError(null);
    setMatch(null);
    setMatchResult(null);
    setSelectedCandidate(null);
    setRegisterError(null);
    setRegisteredParcel(null);
    setPaymentRequested(false);
    setPaymentType("unknown");
    setCodAmount("");
    setShowConfirmModal(false);
  };

  const handleReset = () => {
    setSelectedFile(null);
    setScanResult(null);
    setScanError(null);
    setMatch(null);
    setMatchResult(null);
    setSelectedCandidate(null);
    setRegisterError(null);
    setRegisteredParcel(null);
    setPaymentRequested(false);
    setPaymentType("unknown");
    setCodAmount("");
    setShowConfirmModal(false);
    setFormData({
      recipient_name: '',
      roll_number: '',
      phone_number: '',
      tracking_id: '',
      courier_company: '',
      delivery_address: '',
      hostel_hint: '',
      room_hint: '',
    });
  };

  const handleOpenConfirm = () => {
    setRegisterError(null);
    if (!selectedCandidate) {
      setRegisterError('Please select a matching student from the directory before registering.');
      return;
    }
    if (!formData.recipient_name.trim() || formData.recipient_name.trim().length < 2) {
      setRegisterError('Recipient Name is required (at least 2 characters).');
      return;
    }
    if (!formData.tracking_id.trim() || formData.tracking_id.trim().length < 3) {
      setRegisterError('Tracking Number / AWB is required (at least 3 characters).');
      return;
    }
    if (paymentType === 'unknown' || (paymentType === 'cod' && !/^\d{1,10}(\.\d{1,2})?$/.test(codAmount))) {
      setRegisterError('Resolve the actual payment type and enter a valid COD amount when required.');
      return;
    }
    setShowConfirmModal(true);
  };

  const handleConfirmRegister = async () => {
    if (isRegistering || registeredParcel || paymentRequested || !selectedCandidate) return;

    setIsRegistering(true);
    setRegisterError(null);

    try {
      if (paymentType === 'cod') {
        await api.post('/v1/payments/staff', {
          student_id: selectedCandidate.student_id, tracking_number: tracking.trim(),
          courier: formData.courier_company.trim() || 'Other', amount: codAmount,
          expected_id: reviewedMatch || null,
        });
        setPaymentRequested(true);
        setShowConfirmModal(false);
        return;
      }
      const payload = {
        payment_type: 'prepaid',
        student_id: selectedCandidate.student_id,
        tracking_number: formData.tracking_id.trim(),
        recipient_name: formData.recipient_name.trim(),
        courier_company: formData.courier_company.trim() || 'Other',
        phone_number: formData.phone_number.trim() || null,
        delivery_address: formData.delivery_address.trim() || null,
        raw_ocr_text: scanResult?.extracted_info?.raw_text || null,
        ocr_confidence: scanResult?.extracted_info?.ocr_confidence ?? null,
        staff_confirmed: true,
        ...(reviewedMatch ? { expected_parcel_id: reviewedMatch } : {}),
      };
      const res = await registerParcel(payload);
      if (res?.success && res?.parcel_id) {
        setRegisteredParcel(res);
        setShowConfirmModal(false);
      } else {
        setRegisterError('Unexpected server response. Parcel registration could not be confirmed.');
        setShowConfirmModal(false);
      }
    } catch (err) {
      if (reviewedMatch && err.response?.status === 409) setMatch(null);
      const msg =
        err.response?.data?.error?.message ||
        err.response?.data?.detail ||
        err.message ||
        'Database registration failed. Please retry.';
      setRegisterError(msg);
      setShowConfirmModal(false);
    } finally {
      setIsRegistering(false);
    }
  };

  const handleScan = async () => {
    if (!selectedFile) return;

    setIsScanning(true);
    setScanError(null);

    try {
      const data = await scanParcelLabel(selectedFile);
      setScanResult(data);

      const ext = data.extracted_info || {};
      setFormData({
        recipient_name: ext.recipient_name || '',
        roll_number: ext.roll_number || '',
        phone_number: ext.phone_number || '',
        tracking_id: ext.tracking_id || '',
        courier_company: ext.courier_company || '',
        delivery_address: ext.delivery_address || '',
        hostel_hint: ext.hostel_hint || '',
        room_hint: ext.room_hint || '',
      });

      // Automatically select best match if available and not ambiguous
      if (data.match_result?.best_match && !data.match_result?.is_ambiguous) {
        setSelectedCandidate(data.match_result.best_match);
      } else {
        setMatch(null);
    setMatchResult(null);
    setSelectedCandidate(null);
      }
    } catch (err) {
      const responses = { 400: 'The image is empty or unreadable.', 413: 'The image is too large.',
        415: 'Choose a JPEG, PNG or WebP image.' };
      setScanError(scanTransportMessage(err) || responses[err.response?.status]
        || 'Could not scan this label. Try another image.');
    } finally {
      setIsScanning(false);
    }
  };

  const handleInputChange = (field, value) => {
    setFormData((prev) => ({
      ...prev,
      [field]: value,
    }));
  };

  const getOcrConfidenceBadge = (conf) => {
    if (conf === null || conf === undefined) {
      return (
        <span className="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 text-xs font-semibold">
          OCR Confidence: N/A
        </span>
      );
    }
    const color =
      conf >= 85
        ? 'bg-emerald-100 text-emerald-800 border-emerald-200'
        : conf >= 60
        ? 'bg-amber-100 text-amber-800 border-amber-200'
        : 'bg-rose-100 text-rose-800 border-rose-200';

    return (
      <span className={`px-2.5 py-1 rounded-lg border text-xs font-bold ${color}`}>
        OCR Confidence: {conf.toFixed(1)}%
      </span>
    );
  };

  return (
    <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
      {/* Hub navigation */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3">
        <Link
          to="/hub"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-500 hover:text-brand-600 transition-colors"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Back to Hub Dashboard</span>
        </Link>
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-indigo-50 text-indigo-700 border border-indigo-200 text-xs font-semibold">
          <ShieldCheck className="w-3.5 h-3.5" />
          <span>Parcel intake</span>
        </div>
      </div>

      {/* Scope Notice Banner */}
      <div className="rounded-2xl p-4 bg-gradient-to-r from-sky-50 via-indigo-50 to-slate-50 border border-sky-200 flex items-start gap-3 text-xs text-slate-700">
        <Info className="w-4 h-4 text-sky-600 shrink-0 mt-0.5" />
        <div>
          <span className="font-bold text-slate-900">Operator Review &amp; Registration:</span> Scan the parcel label, verify extracted details, select the matching student, and confirm to register the parcel in the database.
        </div>
      </div>

      {/* Main Grid: Left = Uploader, Right = Extracted Fields & Matching */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Left Column: Label Dropzone & Scanning Controls */}
        <div className="lg:col-span-5 space-y-4">
          <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <ScanLine className="w-4 h-4 text-brand-600" />
                <span>Parcel Label Capture</span>
              </h2>
              {selectedFile && (
                <button
                  type="button"
                  onClick={handleReset}
                  disabled={isScanning}
                  className="text-xs font-semibold text-slate-400 hover:text-slate-600 inline-flex items-center gap-1"
                >
                  <RotateCcw className="w-3 h-3" />
                  <span>Reset</span>
                </button>
              )}
            </div>

            <LabelDropzone
              selectedFile={selectedFile}
              onFileSelect={handleFileSelect}
              onReset={handleReset}
              disabled={isScanning}
            />

            {/* Error Display */}
            {scanError && (
              <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2.5">
                <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                <div className="flex-1 font-medium">{scanError}</div>
              </div>
            )}

            {/* Scan Action Button */}
            <div className="pt-2">
              <button
                type="button"
                onClick={handleScan}
                disabled={!selectedFile || isScanning}
                className={`w-full py-3 px-4 rounded-xl text-sm font-bold flex items-center justify-center gap-2 shadow-md transition-all ${
                  !selectedFile || isScanning
                    ? 'bg-slate-200 text-slate-400 cursor-not-allowed shadow-none'
                    : 'bg-brand-600 hover:bg-brand-700 text-white shadow-brand-500/25 active:scale-[0.99]'
                }`}
              >
                {isScanning ? (
                  <>
                    <div className="w-4 h-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                    <span>Analyzing Image with OCR...</span>
                  </>
                ) : (
                  <>
                    <Sparkles className="w-4 h-4" />
                    <span>Scan Parcel Label</span>
                  </>
                )}
              </button>
            </div>
          </div>

          {/* Metadata snippet if scan complete */}
          {scanResult?.image_metadata && (
            <div className="bg-slate-100/70 rounded-xl p-3.5 text-[11px] text-slate-600 space-y-1 font-medium border border-slate-200">
              <div className="flex justify-between">
                <span>Dimensions:</span>
                <span className="font-semibold text-slate-800">
                  {scanResult.image_metadata.width} × {scanResult.image_metadata.height} px
                </span>
              </div>
              <div className="flex justify-between">
                <span>Processing Time:</span>
                <span className="font-semibold text-slate-800">{scanResult.processing_time_ms} ms</span>
              </div>
              <div className="flex justify-between">
                <span>Preprocessing Steps:</span>
                <span className="font-semibold text-slate-800">
                  {scanResult.image_metadata.preprocessing_steps?.length || 0} applied
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Right Column: Editable Fields & Candidate Student Directory */}
        <div className="lg:col-span-7 space-y-6">
          {scanResult ? (
            <>
              {/* Extraction Confidence & Warnings */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-slate-100">
                  <div>
                    <h3 className="font-bold text-slate-900 text-base">Extracted Parcel Information</h3>
                    <p className="text-xs text-slate-500">
                      Review and correct OCR values before student confirmation.
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    {getOcrConfidenceBadge(scanResult.extracted_info?.ocr_confidence)}
                  </div>
                </div>

                {/* Warnings List */}
                {scanResult.extracted_info?.warnings?.length > 0 && (
                  <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-amber-800 text-xs space-y-1">
                    <div className="font-bold flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                      <span>Extraction Notices:</span>
                    </div>
                    <ul className="list-disc list-inside pl-1 space-y-0.5 text-amber-700">
                      {scanResult.extracted_info.warnings.map((w, idx) => (
                        <li key={idx}>{w}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Form Fields */}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Recipient Name</label>
                    <input
                      type="text"
                      value={formData.recipient_name}
                      onChange={(e) => handleInputChange('recipient_name', e.target.value)}
                      placeholder="e.g. Aarav Sharma"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-medium text-slate-800"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Roll Number</label>
                    <input
                      type="text"
                      value={formData.roll_number}
                      onChange={(e) => handleInputChange('roll_number', e.target.value)}
                      placeholder="e.g. 211500101"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-mono font-medium text-slate-800"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Tracking Number / AWB</label>
                    <input
                      type="text"
                      value={formData.tracking_id}
                      onChange={(e) => handleInputChange('tracking_id', e.target.value)}
                      placeholder="e.g. UD-DEMO-001"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-mono font-medium text-slate-800"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Courier Service</label>
                    <input
                      type="text"
                      value={formData.courier_company}
                      onChange={(e) => handleInputChange('courier_company', e.target.value)}
                      placeholder="e.g. Blue Dart, Delhivery, UniDrop"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-medium text-slate-800"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Phone Number</label>
                    <input
                      type="text"
                      value={formData.phone_number}
                      onChange={(e) => handleInputChange('phone_number', e.target.value)}
                      placeholder="e.g. 9876543210"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-medium text-slate-800"
                    />
                  </div>

                  <div>
                    <label className="font-bold text-slate-700 block mb-1">Delivery Address / Hostel</label>
                    <input
                      type="text"
                      value={formData.delivery_address}
                      onChange={(e) => handleInputChange('delivery_address', e.target.value)}
                      placeholder="e.g. Hostel Block A, Room B-200"
                      className="w-full px-3 py-2 rounded-xl border border-slate-200 bg-slate-50/60 focus:bg-white focus:outline-none focus:ring-2 focus:ring-brand-500 font-medium text-slate-800"
                    />
                  </div>
                </div>
              </div>

              {/* Student Directory Match Candidates */}
              <div className="bg-white rounded-2xl border border-slate-200 p-6 shadow-sm space-y-4">
                <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 pb-3 border-b border-slate-100">
                  <div>
                    <h3 className="font-bold text-slate-900 text-base flex items-center gap-2">
                      <UserCheck className="w-4 h-4 text-brand-600" />
                      <span>Student Directory Matching</span>
                    </h3>
                    <p className="text-xs text-slate-500">
                      Select authoritative student recipient record for staff confirmation.
                    </p>
                  </div>

                  {/* Match Status Badge */}
                  {scanResult.match_result?.is_ambiguous ? (
                    <span className="px-2.5 py-1 rounded-lg bg-amber-100 text-amber-800 border border-amber-200 text-xs font-bold flex items-center gap-1.5">
                      <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                      <span>Ambiguous Match</span>
                    </span>
                  ) : scanResult.match_result?.status === 'matched' ? (
                    <span className="px-2.5 py-1 rounded-lg bg-emerald-100 text-emerald-800 border border-emerald-200 text-xs font-bold flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      <span>Candidate Identified</span>
                    </span>
                  ) : (
                    <span className="px-2.5 py-1 rounded-lg bg-slate-100 text-slate-700 border border-slate-200 text-xs font-bold flex items-center gap-1.5">
                      <HelpCircle className="w-3.5 h-3.5 text-slate-500" />
                      <span>No Direct Match</span>
                    </span>
                  )}
                </div>

                {/* Explanation text */}
                <p className="text-xs text-slate-600 bg-slate-50 p-3 rounded-xl border border-slate-200/80">
                  {scanResult.match_result?.explanation}
                </p>

                {/* Candidates List */}
                {scanResult.match_result?.candidates?.length > 0 ? (
                  <div className="space-y-3">
                    {scanResult.match_result.candidates.map((cand) => {
                      const isSelected = selectedCandidate?.student_id === cand.student_id;
                      return (
                        <div
                          key={cand.student_id}
                          onClick={() => setSelectedCandidate(cand)}
                          className={`p-4 rounded-xl border transition-all cursor-pointer ${
                            isSelected
                              ? 'border-brand-500 bg-brand-50/50 ring-2 ring-brand-500/20'
                              : 'border-slate-200 hover:border-slate-300 bg-white'
                          }`}
                        >
                          <div className="flex items-start justify-between gap-3">
                            <div className="space-y-1">
                              <div className="flex items-center gap-2">
                                <span className="font-extrabold text-sm text-slate-900">
                                  {cand.full_name}
                                </span>
                                <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 text-[11px] font-mono font-bold">
                                  Roll: {cand.roll_number}
                                </span>
                              </div>
                              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                                {cand.department && <span>{cand.department}</span>}
                                {cand.hostel_name && (
                                  <span className="flex items-center gap-1">
                                    <Building className="w-3 h-3 text-slate-400" />
                                    {cand.hostel_name} {cand.room_number ? `(${cand.room_number})` : ''}
                                  </span>
                                )}
                                {cand.phone && (
                                  <span className="flex items-center gap-1">
                                    <Phone className="w-3 h-3 text-slate-400" />
                                    {cand.phone}
                                  </span>
                                )}
                              </div>

                              {/* Match Reasons */}
                              {cand.score_breakdown?.match_reasons?.length > 0 && (
                                <div className="pt-1 flex flex-wrap gap-1.5">
                                  {cand.score_breakdown.match_reasons.map((reason, rIdx) => (
                                    <span
                                      key={rIdx}
                                      className="inline-block text-[10px] px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-medium"
                                    >
                                      {reason}
                                    </span>
                                  ))}
                                </div>
                              )}
                            </div>

                            {/* Score and Selection Badge */}
                            <div className="flex flex-col items-end gap-2 shrink-0">
                              <span
                                className={`text-xs font-extrabold px-2.5 py-1 rounded-xl ${
                                  cand.score >= 85
                                    ? 'bg-emerald-100 text-emerald-800'
                                    : cand.score >= 60
                                    ? 'bg-amber-100 text-amber-800'
                                    : 'bg-slate-100 text-slate-700'
                                }`}
                              >
                                {cand.manual ? 'Directory match' : cand.score.toFixed(1) + '% Match'}
                              </span>

                              <div className="flex items-center gap-1.5 text-xs font-semibold text-brand-600">
                                <input
                                  type="radio"
                                  name="candidate_selection"
                                  checked={isSelected}
                                  onChange={() => setSelectedCandidate(cand)}
                                  className="text-brand-600 focus:ring-brand-500"
                                />
                                <span className="text-[11px]">{isSelected ? 'Selected' : 'Select'}</span>
                              </div>
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="p-6 text-center text-xs text-slate-400 border border-dashed border-slate-200 rounded-xl">
                    No matching student candidate found above threshold. Staff can inspect directory manually.
                  </div>
                )}

                {/* Registration Error Banner */}
                {recipient && tracking.trim().length >= 3 && (
                  <section className="space-y-2 rounded-xl border border-slate-200 p-4 text-sm">
                    <h3 className="font-bold">Expected parcel review</h3>
                    {matchResult?.scope !== matchScope ? <p>Eligible declarations are checked after selecting a recipient.</p> :
                      matchResult.error ? <p role="alert">Expected arrival lookup unavailable. Intake can continue without a link.</p> :
                        !matchResult.items?.length ? <p>No eligible declaration for this tracking number and recipient.</p> :
                          <label>Link a reviewed declaration
                            <select className="ml-2 max-w-full rounded border border-slate-300 p-2"
                              value={reviewedMatch || ''}
                              onChange={event => setMatch({ scope: matchScope, id: event.target.value })}>
                              <option value="">Continue without a match</option>
                              {matchResult.items.map(item => <option key={item.id} value={item.id}>
                                {item.shopping_platform} ? {item.expected_delivery_date} ? Declared {item.payment_type}
                              </option>)}
                            </select>
                          </label>}
                  </section>
                )}
                <div className="flex flex-wrap items-end gap-3 text-sm">
                  <label>Actual payment type
                    <select className="ml-2 rounded border p-2" disabled={isRegistering || !!registeredParcel || paymentRequested}
                      value={paymentType} onChange={event => setPaymentType(event.target.value)}>
                      <option value="unknown">Unknown</option><option value="prepaid">Prepaid</option><option value="cod">COD</option>
                    </select>
                  </label>
                  {paymentType === 'cod' && <label>Actual COD amount (INR)
                    <input className="ml-2 max-w-full rounded border p-2" type="number" min="0.01" step="0.01"
                      disabled={isRegistering || paymentRequested} value={codAmount} onChange={event => setCodAmount(event.target.value)} />
                  </label>}
                  {paymentRequested && <p role="status">COD request created. Confirm courier payment and physical receipt from the hub dashboard.</p>}
                </div>
                {registerError && (
                  <div className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs flex items-start gap-2.5">
                    <AlertCircle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
                    <div className="flex-1 font-medium">{registerError}</div>
                  </div>
                )}

                {/* Registration Success Banner */}
                {registeredParcel && (
                  <div className="p-4 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 font-bold text-sm text-emerald-800">
                        <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                        <span>Parcel Registered Successfully</span>
                      </div>
                      <span className="px-2 py-0.5 rounded bg-emerald-200/70 text-emerald-900 font-mono text-[11px] font-bold uppercase">
                        {registeredParcel.status}
                      </span>
                    </div>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-emerald-800">
                      <div>
                        <span className="font-semibold">Parcel ID:</span>{' '}
                        <span className="font-mono font-bold">{registeredParcel.parcel_id}</span>
                      </div>
                      <div>
                        <span className="font-semibold">Tracking:</span>{' '}
                        <span className="font-mono font-bold">{registeredParcel.tracking_number}</span>
                      </div>
                    </div>
                    <div className="pt-1">
                      <button
                        type="button"
                        onClick={handleReset}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs transition-colors"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        <span>Scan Next Parcel</span>
                      </button>
                    </div>
                  </div>
                )}

                {/* Final Confirmation Action Box (Phase 3G) */}
                <div className="pt-4 border-t border-slate-100 flex flex-col sm:flex-row items-center justify-between gap-3">
                  <div className="text-xs text-slate-500">
                    {selectedCandidate ? (
                      <span>
                        Selected:{' '}
                        <strong className="text-slate-800">{selectedCandidate.full_name}</strong> (
                        {selectedCandidate.roll_number})
                      </span>
                    ) : (
                      <span>No student candidate selected yet.</span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={handleOpenConfirm}
                      disabled={isRegistering || !!registeredParcel || paymentRequested}
                      className={`px-4 py-2.5 rounded-xl text-xs font-bold flex items-center gap-2 transition-all ${
                        isRegistering || !!registeredParcel
                          ? 'bg-slate-200 text-slate-400 cursor-not-allowed'
                          : 'bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm active:scale-[0.99]'
                      }`}
                    >
                      {isRegistering ? (
                        <>
                          <div className="w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                          <span>Registering...</span>
                        </>
                      ) : registeredParcel ? (
                        <>
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>Registered</span>
                        </>
                      ) : (
                        <>
                          <span>Register Parcel</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </>
                      )}
                    </button>
                  </div>
                </div>
              </div>
            </>
          ) : (
            /* Placeholder when no scan performed yet */
            <div className="bg-white rounded-2xl border border-slate-200 p-12 text-center shadow-sm flex flex-col items-center justify-center space-y-3 min-h-[420px]">
              <div className="w-14 h-14 rounded-2xl bg-slate-100 text-slate-400 flex items-center justify-center">
                <FileText className="w-7 h-7" />
              </div>
              <h3 className="font-bold text-slate-800 text-base">No Parcel Scanned Yet</h3>
              <form className="flex flex-wrap items-end justify-center gap-2 text-sm" onSubmit={startManualIntake}>
                <label>Exact student roll number
                  <input className="ml-2 max-w-full rounded border p-2" required maxLength={40} value={manualRoll}
                    onChange={event => setManualRoll(event.target.value)} />
                </label>
                <button className="rounded-lg border px-3 py-2 font-semibold" disabled={lookingUp || isScanning}>
                  {lookingUp ? 'Looking up?' : 'Start manual intake'}
                </button>
              </form>
              <p className="text-xs text-slate-500 max-w-sm leading-relaxed">
                Upload or capture a parcel shipping label on the left and click &ldquo;Scan Parcel Label&rdquo; to extract entity fields and match student records.
              </p>
            </div>
          )}
        </div>
      </div>

      {/* Staff Confirmation Modal */}
      {showConfirmModal && selectedCandidate && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl border border-slate-200 shadow-xl max-w-md w-full p-6 space-y-4">
            <div className="flex items-center gap-2 text-slate-900 font-bold text-base">
              <ShieldCheck className="w-5 h-5 text-emerald-600" />
              <span>Confirm Parcel Registration</span>
            </div>
            <p className="text-xs text-slate-600">
              {paymentType === 'cod' ? 'Confirm the recipient and amount to request payment. Actual receipt is recorded later.' : 'Confirm the physical parcel and recipient before registration.'} {reviewedMatch ? "The selected declaration will be used when receipt is registered." : "No declaration will be linked."}
            </p>
            <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-xs space-y-1.5">
              <div className="flex justify-between">
                <span className="text-slate-500">Student:</span>
                <span className="font-bold text-slate-900">{selectedCandidate.full_name}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Roll Number:</span>
                <span className="font-mono font-bold text-slate-900">{selectedCandidate.roll_number}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Tracking ID:</span>
                <span className="font-mono font-bold text-slate-900">{formData.tracking_id}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate-500">Courier:</span>
                <span className="font-semibold text-slate-800">{formData.courier_company || 'Other'}</span>
              </div>
            </div>
            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                disabled={isRegistering}
                onClick={() => setShowConfirmModal(false)}
                className="px-3.5 py-2 rounded-xl border border-slate-200 text-slate-700 hover:bg-slate-50 text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={isRegistering}
                onClick={handleConfirmRegister}
                className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
              >
                {isRegistering ? 'Registering...' : 'Confirm & Register'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
