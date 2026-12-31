import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import {
  confirmTotp,
  disableTotp,
  fetchMyProfile,
  setupTotp,
  updateMyProfile,
  type TotpSetupResponse,
} from '../services/securityApi';
import type { AvailabilityStatus } from '../types/auth';
import { formatRoleLabel, WORK_STATUS_OPTIONS } from './WorkStatusBadge';
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Loader2,
  Mail,
  Save,
  ShieldCheck,
  Smartphone,
  X,
} from 'lucide-react';

interface ProfilePageProps {
  isOpen: boolean;
  onClose: () => void;
}

interface ProfileSnapshot {
  fullName: string;
  phone: string;
  department: string;
  location: string;
  bio: string;
  availability: AvailabilityStatus;
}

function getInitials(name: string, username: string): string {
  const source = (name || username || '').trim();
  if (!source) return 'U';
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

function formatSignInDate(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  try {
    return parsed.toLocaleString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZoneName: 'short',
    });
  } catch {
    return parsed.toLocaleString();
  }
}

function isValidContactNumber(value: string): boolean {
  const trimmed = value.trim();
  if (!trimmed) return true;
  if (!/^[+\d\s().-]{7,20}$/.test(trimmed)) return false;
  const digits = trimmed.replace(/\D/g, '');
  return digits.length >= 7 && digits.length <= 15;
}

export const ProfilePage: React.FC<ProfilePageProps> = ({ isOpen, onClose }) => {
  const { user, updateUserProfile } = useAuth();

  const initialFromUser: ProfileSnapshot = useMemo(
    () => ({
      fullName: user?.display_name || '',
      phone: user?.phone_number || '',
      department: user?.department || '',
      location: user?.location || '',
      bio: user?.bio || '',
      availability: user?.availability_status || 'at_work',
    }),
    [user]
  );

  const [fullName, setFullName] = useState(initialFromUser.fullName);
  const [phone, setPhone] = useState(initialFromUser.phone);
  const [department, setDepartment] = useState(initialFromUser.department);
  const [location, setLocation] = useState(initialFromUser.location);
  const [bio, setBio] = useState(initialFromUser.bio);
  const [availability, setAvailability] = useState<AvailabilityStatus>(
    initialFromUser.availability
  );
  const [baseline, setBaseline] = useState<ProfileSnapshot>(initialFromUser);

  const [email, setEmail] = useState(user?.email || '');
  const [lastSignIn, setLastSignIn] = useState(user?.last_signed_in_at || null);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [closing, setClosing] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [phoneError, setPhoneError] = useState<string | null>(null);
  const [totpEnabled, setTotpEnabled] = useState<boolean>(Boolean(user?.totp_enabled));
  const [totpSetup, setTotpSetup] = useState<TotpSetupResponse | null>(null);
  const [totpCode, setTotpCode] = useState('');
  const [totpBusy, setTotpBusy] = useState(false);

  const modalRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const radioRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const isDirty =
    fullName !== baseline.fullName ||
    phone !== baseline.phone ||
    department !== baseline.department ||
    location !== baseline.location ||
    bio !== baseline.bio ||
    availability !== baseline.availability;

  const triggerClose = useCallback(() => {
    setClosing(true);
    window.setTimeout(() => {
      setClosing(false);
      setConfirmDiscard(false);
      onClose();
    }, 140);
  }, [onClose]);

  const requestClose = useCallback(() => {
    if (saving) return;
    if (isDirty && !confirmDiscard) {
      setConfirmDiscard(true);
      return;
    }
    setFullName(baseline.fullName);
    setPhone(baseline.phone);
    setDepartment(baseline.department);
    setLocation(baseline.location);
    setBio(baseline.bio);
    setAvailability(baseline.availability);
    setPhoneError(null);
    setErrorMsg(null);
    setSavedMsg(null);
    triggerClose();
  }, [saving, isDirty, confirmDiscard, baseline, triggerClose]);

  useEffect(() => {
    if (!isOpen) return;
    previousFocusRef.current = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    setSavedMsg(null);
    setErrorMsg(null);
    setPhoneError(null);
    setConfirmDiscard(false);
    setClosing(false);

    let cancelled = false;
    setLoading(true);
    fetchMyProfile()
      .then((profile) => {
        if (cancelled) return;
        const status = (profile.availability_status as AvailabilityStatus) || 'at_work';
        const nextSnapshot: ProfileSnapshot = {
          fullName: profile.full_name || '',
          phone: profile.phone_number || '',
          department: profile.department || '',
          location: profile.location || '',
          bio: profile.bio || '',
          availability: status,
        };
        setFullName(nextSnapshot.fullName);
        setPhone(nextSnapshot.phone);
        setDepartment(nextSnapshot.department);
        setLocation(nextSnapshot.location);
        setBio(nextSnapshot.bio);
        setAvailability(nextSnapshot.availability);
        setBaseline(nextSnapshot);
        setEmail(profile.email || '');
        setLastSignIn(profile.last_signed_in_at);
        updateUserProfile({
          display_name: profile.full_name,
          email: profile.email,
          phone_number: profile.phone_number,
          availability_status: status,
          department: profile.department,
          location: profile.location,
          bio: profile.bio,
          last_signed_in_at: profile.last_signed_in_at,
        });
      })
      .catch(() => {
        // Fall back to existing session state if offline/unauthenticated
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
      document.body.style.overflow = prevOverflow;
      previousFocusRef.current?.focus?.();
    };
  }, [isOpen]);

  // Focus trap & Escape key handling
  useEffect(() => {
    if (!isOpen) return;

    const focusFirst = window.setTimeout(() => {
      const container = modalRef.current;
      if (!container) return;
      const focusables = container.querySelectorAll<HTMLElement>(
        'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (focusables.length > 0) {
        focusables[0].focus();
      }
    }, 30);

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        requestClose();
        return;
      }
      if (e.key !== 'Tab') return;
      const container = modalRef.current;
      if (!container) return;
      const focusables = Array.from(
        container.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => el.offsetParent !== null);
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(focusFirst);
      document.removeEventListener('keydown', handleKeyDown);
    };
  }, [isOpen, requestClose]);

  if (!isOpen || !user) return null;

  const handleRadioKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') {
      e.preventDefault();
      const next = (idx + 1) % WORK_STATUS_OPTIONS.length;
      setAvailability(WORK_STATUS_OPTIONS[next].value);
      setConfirmDiscard(false);
      radioRefs.current[next]?.focus();
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') {
      e.preventDefault();
      const prev = (idx - 1 + WORK_STATUS_OPTIONS.length) % WORK_STATUS_OPTIONS.length;
      setAvailability(WORK_STATUS_OPTIONS[prev].value);
      setConfirmDiscard(false);
      radioRefs.current[prev]?.focus();
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (saving) return;

    setSavedMsg(null);
    setErrorMsg(null);
    setConfirmDiscard(false);

    if (!isValidContactNumber(phone)) {
      setPhoneError('Enter a valid contact number.');
      return;
    }
    setPhoneError(null);

    setSaving(true);
    try {
      const updated = await updateMyProfile({
        full_name: fullName.trim() || undefined,
        phone_number: phone.trim(),
        department: department.trim(),
        location: location.trim(),
        bio: bio.trim(),
        availability_status: availability,
      });
      const status = (updated.availability_status as AvailabilityStatus) || 'at_work';
      const nextSnapshot: ProfileSnapshot = {
        fullName: updated.full_name || '',
        phone: updated.phone_number || '',
        department: updated.department || '',
        location: updated.location || '',
        bio: updated.bio || '',
        availability: status,
      };
      setFullName(nextSnapshot.fullName);
      setPhone(nextSnapshot.phone);
      setDepartment(nextSnapshot.department);
      setLocation(nextSnapshot.location);
      setBio(nextSnapshot.bio);
      setAvailability(nextSnapshot.availability);
      setBaseline(nextSnapshot);

      updateUserProfile({
        display_name: updated.full_name,
        phone_number: updated.phone_number,
        availability_status: status,
        department: updated.department,
        location: updated.location,
        bio: updated.bio,
      });
      setSavedMsg('Profile updated successfully.');
    } catch {
      setErrorMsg("We couldn't save your changes. Please try again.");
    } finally {
      setSaving(false);
    }
  };

  const displayTitle = fullName.trim() || user.display_name || user.username;
  const initials = getInitials(displayTitle, user.username);
  const roleLabel = formatRoleLabel(user.role);

  return (
    <div
      onClick={requestClose}
      className={`fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#101828]/40 backdrop-blur-[2px] ${
        closing ? 'drishti-modal-backdrop-close' : 'drishti-modal-backdrop-open'
      }`}
    >
      <div
        ref={modalRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="profile-modal-title"
        onClick={(e) => e.stopPropagation()}
        className="drishti-modal-panel-open w-full max-w-[720px] max-h-[90dvh] flex flex-col bg-white border border-[#E4E7EC] rounded-[14px] shadow-xl text-[#101828] overflow-hidden"
      >
        {/* 1. Employee Identity Header */}
        <div className="px-6 sm:px-7 py-5 sm:py-6 border-b border-[#E4E7EC] flex items-start justify-between gap-4 shrink-0">
          <div className="flex items-start gap-4 min-w-0 flex-1">
            <div
              aria-hidden="true"
              className="w-14 h-14 sm:w-15 sm:h-15 rounded-full bg-[#EFF6FF] border border-[#B2DDFF] flex items-center justify-center text-[#175CD3] font-semibold text-[18px] shrink-0 select-none"
            >
              {initials}
            </div>

            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2.5 flex-wrap">
                <h2
                  id="profile-modal-title"
                  className="text-[20px] sm:text-[22px] font-semibold text-[#101828] leading-snug truncate max-w-full"
                >
                  {displayTitle}
                </h2>
                <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-[#F7F9FC] border border-[#E4E7EC] text-[12px] font-medium text-[#475467] shrink-0">
                  {roleLabel}
                </span>
              </div>

              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-[#475467]">
                <span className="truncate">@{user.username}</span>
                {email && (
                  <span className="inline-flex items-center gap-1.5 min-w-0 break-all">
                    <Mail className="w-3.5 h-3.5 text-[#667085] shrink-0" />
                    <span>{email}</span>
                  </span>
                )}
              </div>

              <div className="mt-1 text-[12px] text-[#667085] sa-tabular">
                {lastSignIn ? `Last sign-in: ${formatSignInDate(lastSignIn)}` : 'No prior sign-in recorded'}
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={requestClose}
            aria-label="Close profile"
            className="h-9 w-9 inline-flex items-center justify-center rounded-[8px] text-[#667085] hover:text-[#101828] hover:bg-[#F7F9FC] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175CD3] transition-colors duration-150 cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Scrollable Form Body */}
        <form id="employee-profile-form" onSubmit={handleSave} className="flex-1 overflow-y-auto px-6 sm:px-7 py-6 space-y-6">
          {/* 2. Work Status Selector */}
          <section aria-labelledby="work-status-heading">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3
                  id="work-status-heading"
                  className="text-[15px] font-semibold text-[#101828]"
                >
                  Work status
                </h3>
                <p className="text-[13px] text-[#475467] mt-0.5">
                  Update your current availability for your team.
                </p>
              </div>
              {loading && (
                <span className="inline-flex items-center gap-1.5 text-[12px] text-[#667085]">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Syncing
                </span>
              )}
            </div>

            <div
              role="radiogroup"
              aria-labelledby="work-status-heading"
              className="mt-3 grid grid-cols-1 sm:grid-cols-3 gap-3"
            >
              {WORK_STATUS_OPTIONS.map((opt, idx) => {
                const Icon = opt.icon;
                const active = availability === opt.value;
                return (
                  <button
                    key={opt.value}
                    ref={(el) => {
                      radioRefs.current[idx] = el;
                    }}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    tabIndex={active ? 0 : -1}
                    onClick={() => {
                      setAvailability(opt.value);
                      setConfirmDiscard(false);
                      setSavedMsg(null);
                    }}
                    onKeyDown={(e) => handleRadioKeyDown(e, idx)}
                    className={`relative text-left p-3.5 rounded-[10px] border transition-colors duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175CD3] cursor-pointer ${
                      active
                        ? opt.selectedCardClass
                        : 'bg-white border-[#E4E7EC] text-[#101828] hover:bg-[#F7F9FC]'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Icon
                          className={`w-4 h-4 shrink-0 ${
                            active ? opt.iconColorClass : 'text-[#667085]'
                          }`}
                        />
                        <span className="text-[14px] font-medium">{opt.label}</span>
                      </div>
                      {active && (
                        <span
                          aria-hidden="true"
                          className="w-4 h-4 rounded-full bg-white/80 flex items-center justify-center shrink-0"
                        >
                          <Check className={`w-3 h-3 ${opt.iconColorClass}`} />
                        </span>
                      )}
                    </div>
                    <p
                      className={`mt-1.5 text-[12px] leading-snug ${
                        active ? 'opacity-90' : 'text-[#667085]'
                      }`}
                    >
                      {opt.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </section>

          {/* 3. Profile Information Section */}
          <section aria-labelledby="profile-info-heading" className="pt-5 border-t border-[#E4E7EC]">
            <div>
              <h3
                id="profile-info-heading"
                className="text-[15px] font-semibold text-[#101828]"
              >
                Profile information
              </h3>
              <p className="text-[12px] text-[#667085] mt-0.5">
                All fields in this section are optional.
              </p>
            </div>

            <div className="mt-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="profile-display-name"
                  className="block text-[13px] font-medium text-[#344054] mb-1.5"
                >
                  Display name
                </label>
                <input
                  id="profile-display-name"
                  type="text"
                  value={fullName}
                  onChange={(e) => {
                    setFullName(e.target.value);
                    setConfirmDiscard(false);
                    setSavedMsg(null);
                  }}
                  placeholder="Enter your preferred name"
                  className="w-full h-[42px] px-3.5 rounded-[8px] border border-[#D0D5DD] bg-white text-[14px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none focus:border-[#175CD3] focus:ring-2 focus:ring-[#175CD3]/15 transition-colors duration-150"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-contact-number"
                  className="block text-[13px] font-medium text-[#344054] mb-1.5"
                >
                  Contact number
                </label>
                <input
                  id="profile-contact-number"
                  type="tel"
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value);
                    if (phoneError) setPhoneError(null);
                    setConfirmDiscard(false);
                    setSavedMsg(null);
                  }}
                  placeholder="Enter your contact number"
                  aria-invalid={Boolean(phoneError)}
                  aria-describedby={phoneError ? 'profile-contact-error' : undefined}
                  className={`w-full h-[42px] px-3.5 rounded-[8px] border bg-white text-[14px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none focus:ring-2 transition-colors duration-150 ${
                    phoneError
                      ? 'border-[#F04438] focus:border-[#F04438] focus:ring-[#F04438]/15'
                      : 'border-[#D0D5DD] focus:border-[#175CD3] focus:ring-[#175CD3]/15'
                  }`}
                />
                {phoneError && (
                  <p id="profile-contact-error" className="mt-1 text-[12px] text-[#B42318]">
                    {phoneError}
                  </p>
                )}
              </div>

              <div>
                <label
                  htmlFor="profile-department"
                  className="block text-[13px] font-medium text-[#344054] mb-1.5"
                >
                  Department or unit
                </label>
                <input
                  id="profile-department"
                  type="text"
                  value={department}
                  onChange={(e) => {
                    setDepartment(e.target.value);
                    setConfirmDiscard(false);
                    setSavedMsg(null);
                  }}
                  placeholder="e.g. Security Operations"
                  className="w-full h-[42px] px-3.5 rounded-[8px] border border-[#D0D5DD] bg-white text-[14px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none focus:border-[#175CD3] focus:ring-2 focus:ring-[#175CD3]/15 transition-colors duration-150"
                />
              </div>

              <div>
                <label
                  htmlFor="profile-location"
                  className="block text-[13px] font-medium text-[#344054] mb-1.5"
                >
                  Assigned location
                </label>
                <input
                  id="profile-location"
                  type="text"
                  value={location}
                  onChange={(e) => {
                    setLocation(e.target.value);
                    setConfirmDiscard(false);
                    setSavedMsg(null);
                  }}
                  placeholder="e.g. New Delhi Command Centre"
                  className="w-full h-[42px] px-3.5 rounded-[8px] border border-[#D0D5DD] bg-white text-[14px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none focus:border-[#175CD3] focus:ring-2 focus:ring-[#175CD3]/15 transition-colors duration-150"
                />
              </div>

              <div className="sm:col-span-2">
                <label
                  htmlFor="profile-shift-notes"
                  className="block text-[13px] font-medium text-[#344054] mb-1.5"
                >
                  Shift notes
                </label>
                <textarea
                  id="profile-shift-notes"
                  rows={3}
                  value={bio}
                  onChange={(e) => {
                    setBio(e.target.value);
                    setConfirmDiscard(false);
                    setSavedMsg(null);
                  }}
                  placeholder="Add a brief note about your current assignment or availability."
                  className="w-full px-3.5 py-2.5 rounded-[8px] border border-[#D0D5DD] bg-white text-[14px] text-[#101828] placeholder:text-[#98A2B3] focus:outline-none focus:border-[#175CD3] focus:ring-2 focus:ring-[#175CD3]/15 transition-colors duration-150 resize-y"
                />
                <p className="mt-1.5 text-[12px] text-[#667085]">
                  Visible to authorised team members in the directory.
                </p>
              </div>
            </div>
          </section>

          {/* 4. Authenticator App (Google / Microsoft) */}
          <section className="rounded-[12px] border border-[#E4E7EC] bg-[#F9FAFB] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-start gap-2.5">
                <div className="w-9 h-9 rounded-[8px] bg-white border border-[#E4E7EC] flex items-center justify-center shrink-0">
                  <Smartphone className="w-4 h-4 text-[#175CD3]" />
                </div>
                <div>
                  <h3 className="text-[14px] font-semibold text-[#101828]">
                    Authenticator App (Google / Microsoft)
                  </h3>
                  <p className="text-[12px] text-[#475467]">
                    {totpEnabled
                      ? 'Active — you will be asked for a 6-digit authenticator code at login, with Email OTP fallback if your phone is unavailable.'
                      : 'Optional 2FA using Google Authenticator or Microsoft Authenticator. Email OTP remains available as fallback.'}
                  </p>
                </div>
              </div>
              {totpEnabled ? (
                <button
                  type="button"
                  disabled={totpBusy}
                  onClick={async () => {
                    setTotpBusy(true);
                    setErrorMsg(null);
                    setSavedMsg(null);
                    try {
                      await disableTotp();
                      setTotpEnabled(false);
                      setTotpSetup(null);
                      setTotpCode('');
                      updateUserProfile({ totp_enabled: false });
                      setSavedMsg('Authenticator App disabled. Login will use Email OTP.');
                    } catch (err) {
                      setErrorMsg(err instanceof Error ? err.message : 'Failed to disable authenticator.');
                    } finally {
                      setTotpBusy(false);
                    }
                  }}
                  className="h-9 px-3.5 rounded-[8px] border border-[#FECDCA] bg-white hover:bg-[#FEF3F2] text-[12px] font-medium text-[#B42318] cursor-pointer"
                >
                  {totpBusy ? 'Updating...' : 'Disable Authenticator'}
                </button>
              ) : !totpSetup ? (
                <button
                  type="button"
                  disabled={totpBusy}
                  onClick={async () => {
                    setTotpBusy(true);
                    setErrorMsg(null);
                    setSavedMsg(null);
                    try {
                      const data = await setupTotp();
                      setTotpSetup(data);
                      setTotpCode('');
                    } catch (err) {
                      setErrorMsg(err instanceof Error ? err.message : 'Failed to start authenticator setup.');
                    } finally {
                      setTotpBusy(false);
                    }
                  }}
                  className="h-9 px-3.5 rounded-[8px] bg-[#175CD3] hover:bg-[#1849A9] text-white text-[12px] font-medium inline-flex items-center gap-1.5 cursor-pointer"
                >
                  <ShieldCheck className="w-3.5 h-3.5" />
                  {totpBusy ? 'Preparing...' : 'Set Up Authenticator'}
                </button>
              ) : null}
            </div>

            {totpSetup && !totpEnabled && (
              <div className="pt-3 border-t border-[#E4E7EC] flex flex-col sm:flex-row items-center gap-4">
                <img
                  src={totpSetup.qr_data_url}
                  alt="Authenticator QR Code"
                  className="w-36 h-36 rounded-[8px] border border-[#D0D5DD] bg-white p-1.5 shrink-0"
                />
                <div className="flex-1 w-full space-y-2.5">
                  <div className="text-[12px] text-[#344054]">
                    1. Scan this QR code in <strong>Google Authenticator</strong> or{' '}
                    <strong>Microsoft Authenticator</strong>.
                  </div>
                  <div className="text-[11px] font-mono text-[#475467] bg-white border border-[#E4E7EC] rounded-[6px] px-2.5 py-1.5 break-all select-all">
                    Secret: {totpSetup.secret}
                  </div>
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      inputMode="numeric"
                      maxLength={6}
                      value={totpCode}
                      onChange={(e) => setTotpCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
                      placeholder="Enter 6-digit code"
                      className="h-9 flex-1 px-3 rounded-[8px] border border-[#D0D5DD] bg-white text-[13px] font-mono text-[#101828]"
                    />
                    <button
                      type="button"
                      disabled={totpBusy || totpCode.length !== 6}
                      onClick={async () => {
                        setTotpBusy(true);
                        setErrorMsg(null);
                        setSavedMsg(null);
                        try {
                          await confirmTotp(totpCode);
                          setTotpEnabled(true);
                          setTotpSetup(null);
                          setTotpCode('');
                          updateUserProfile({ totp_enabled: true });
                          setSavedMsg('Authenticator App verified and enabled.');
                        } catch (err) {
                          setErrorMsg(err instanceof Error ? err.message : 'Invalid authenticator code.');
                        } finally {
                          setTotpBusy(false);
                        }
                      }}
                      className="h-9 px-3.5 rounded-[8px] bg-[#067647] hover:bg-[#055E39] disabled:opacity-50 text-white text-[12px] font-medium cursor-pointer"
                    >
                      Verify &amp; Enable
                    </button>
                  </div>
                </div>
              </div>
            )}
          </section>

          {/* Status Feedback Banner */}
          <div aria-live="polite">
            {savedMsg && (
              <div className="p-3 rounded-[8px] bg-[#ECFDF3] border border-[#ABEFC6] text-[#067647] text-[13px] flex items-center gap-2">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>{savedMsg}</span>
              </div>
            )}

            {errorMsg && (
              <div className="p-3 rounded-[8px] bg-[#FEF3F2] border border-[#FECDCA] text-[#B42318] text-[13px] flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            )}
          </div>
        </form>

        {/* 4. Action Footer */}
        <div className="px-6 sm:px-7 py-4 bg-[#F9FAFB] border-t border-[#E4E7EC] flex flex-wrap items-center justify-between gap-3 shrink-0">
          {confirmDiscard ? (
            <div className="flex flex-wrap items-center justify-between gap-3 w-full">
              <span className="text-[13px] font-medium text-[#B54708]">
                Discard unsaved changes?
              </span>
              <div className="flex items-center gap-2.5 ml-auto">
                <button
                  type="button"
                  onClick={() => setConfirmDiscard(false)}
                  className="h-9 px-3.5 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] text-[13px] font-medium text-[#344054] transition-colors duration-150 cursor-pointer"
                >
                  Keep editing
                </button>
                <button
                  type="button"
                  onClick={requestClose}
                  className="h-9 px-3.5 rounded-[8px] bg-[#B42318] hover:bg-[#912018] text-white text-[13px] font-medium transition-colors duration-150 cursor-pointer"
                >
                  Discard changes
                </button>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-end gap-2.5 w-full">
              <button
                type="button"
                onClick={requestClose}
                disabled={saving}
                className="h-9 px-4 rounded-[8px] border border-[#E4E7EC] bg-white hover:bg-[#F7F9FC] active:bg-[#F2F4F7] disabled:opacity-60 text-[14px] font-medium text-[#344054] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175CD3] transition-colors duration-150 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="employee-profile-form"
                disabled={saving}
                className="h-9 inline-flex items-center gap-1.5 px-4 rounded-[8px] bg-[#175CD3] hover:bg-[#1849A9] active:bg-[#153E8F] disabled:opacity-60 text-white text-[14px] font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-[#175CD3] focus-visible:ring-offset-2 transition-colors duration-150 cursor-pointer"
              >
                {saving ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Save className="w-4 h-4" />
                )}
                <span>{saving ? 'Saving...' : 'Save changes'}</span>
              </button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
