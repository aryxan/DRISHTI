import React, { useEffect, useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { fetchMyProfile, updateMyProfile } from '../services/securityApi';
import type { AvailabilityStatus } from '../types/auth';
import { DrishtiLoadingOverlay } from './DrishtiLoadingOverlay';
import {
  Briefcase,
  Building2,
  CheckCircle2,
  Clock,
  Mail,
  MapPin,
  Palmtree,
  Phone,
  Save,
  Shield,
  User,
  X,
} from 'lucide-react';

interface ProfilePageProps {
  isOpen: boolean;
  onClose: () => void;
}

const AVAILABILITY_OPTIONS: {
  value: AvailabilityStatus;
  label: string;
  icon: typeof Briefcase;
  activeClass: string;
}[] = [
  {
    value: 'at_work',
    label: 'At Work',
    icon: Briefcase,
    activeClass: 'bg-emerald-600 text-white border-emerald-600 shadow-xs',
  },
  {
    value: 'away',
    label: 'Away',
    icon: Clock,
    activeClass: 'bg-amber-500 text-white border-amber-500 shadow-xs',
  },
  {
    value: 'holiday',
    label: 'Holiday',
    icon: Palmtree,
    activeClass: 'bg-[#1D4ED8] text-white border-[#1D4ED8] shadow-xs',
  },
];

export const ProfilePage: React.FC<ProfilePageProps> = ({ isOpen, onClose }) => {
  const { user, updateUserProfile } = useAuth();
  const [fullName, setFullName] = useState(user?.display_name || '');
  const [phone, setPhone] = useState(user?.phone_number || '');
  const [department, setDepartment] = useState(user?.department || '');
  const [location, setLocation] = useState(user?.location || '');
  const [bio, setBio] = useState(user?.bio || '');
  const [availability, setAvailability] = useState<AvailabilityStatus>(
    user?.availability_status || 'at_work'
  );
  const [email, setEmail] = useState(user?.email || '');
  const [lastSignIn, setLastSignIn] = useState(user?.last_signed_in_at || null);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    setSavedMsg(null);
    setErrorMsg(null);
    let cancelled = false;
    setLoading(true);
    fetchMyProfile()
      .then((profile) => {
        if (cancelled) return;
        const status = (profile.availability_status as AvailabilityStatus) || 'at_work';
        setFullName(profile.full_name || '');
        setPhone(profile.phone_number || '');
        setDepartment(profile.department || '');
        setLocation(profile.location || '');
        setBio(profile.bio || '');
        setAvailability(status);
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
    };
  }, [isOpen]);

  if (!isOpen || !user) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSavedMsg(null);
    setErrorMsg(null);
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
      updateUserProfile({
        display_name: updated.full_name,
        phone_number: updated.phone_number,
        availability_status: status,
        department: updated.department,
        location: updated.location,
        bio: updated.bio,
      });
      setSavedMsg('Profile & availability status saved.');
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to save profile.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/45 backdrop-blur-sm overflow-y-auto">
      <div className="bg-white border border-slate-200 rounded-2xl max-w-2xl w-full p-6 md:p-8 shadow-2xl relative text-[#0F172A] my-8">
        <button
          type="button"
          onClick={onClose}
          aria-label="Close profile"
          className="absolute top-5 right-5 p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>

        {/* Profile Header */}
        <div className="flex flex-wrap items-center gap-4 pb-5 border-b border-slate-200">
          <div className="w-14 h-14 rounded-2xl bg-[#1D4ED8]/10 border border-[#1D4ED8]/20 flex items-center justify-center text-[#1D4ED8] font-heading font-bold text-xl shrink-0">
            {(fullName || user.username).slice(0, 2).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-lg font-bold font-heading text-[#0F172A]">
                {fullName || user.display_name || user.username}
              </h2>
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-slate-100 border border-slate-200 text-[10px] font-mono font-bold uppercase text-[#1D4ED8]">
                <Shield className="w-3 h-3" />
                {user.role}
              </span>
            </div>
            <div className="text-xs font-mono text-slate-500 mt-0.5 flex flex-wrap items-center gap-3">
              <span>@{user.username}</span>
              {email && (
                <span className="inline-flex items-center gap-1">
                  <Mail className="w-3 h-3" />
                  {email}
                </span>
              )}
            </div>
            {lastSignIn && (
              <div className="text-[11px] font-mono text-slate-400 mt-1">
                Last signed in: {new Date(lastSignIn).toLocaleString()}
              </div>
            )}
          </div>
        </div>

        <form onSubmit={handleSave} className="space-y-5 mt-5">
          {/* Availability Status Toggle */}
          <div>
            <label className="block text-xs font-mono font-semibold text-slate-700 mb-2 uppercase tracking-wider">
              Availability Status
            </label>
            <div className="grid grid-cols-3 gap-2.5">
              {AVAILABILITY_OPTIONS.map((opt) => {
                const Icon = opt.icon;
                const active = availability === opt.value;
                return (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => setAvailability(opt.value)}
                    className={`py-2.5 px-3 rounded-xl border text-xs font-mono font-semibold flex items-center justify-center gap-2 transition-all cursor-pointer ${
                      active
                        ? opt.activeClass
                        : 'bg-[#F8FAFC] border-slate-200 text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <Icon className="w-3.5 h-3.5" />
                    {opt.label}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Optional Public Portal Details */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-mono text-slate-600 mb-1">
                Display Name (Optional)
              </label>
              <div className="relative">
                <User className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Full Name"
                  className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-600 mb-1">
                Contact Phone (Optional)
              </label>
              <div className="relative">
                <Phone className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="+91-..."
                  className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-600 mb-1">
                Department / Unit (Optional)
              </label>
              <div className="relative">
                <Building2 className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={department}
                  onChange={(e) => setDepartment(e.target.value)}
                  placeholder="e.g. SOC Operations"
                  className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono text-slate-600 mb-1">
                Station / Location (Optional)
              </label>
              <div className="relative">
                <MapPin className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={location}
                  onChange={(e) => setLocation(e.target.value)}
                  placeholder="e.g. New Delhi HQ"
                  className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl pl-9 pr-3 py-2 text-xs font-mono focus:outline-none"
                />
              </div>
            </div>
          </div>

          <div>
            <label className="block text-xs font-mono text-slate-600 mb-1">
              Shift Note / Bio (Optional)
            </label>
            <textarea
              rows={2}
              value={bio}
              onChange={(e) => setBio(e.target.value)}
              placeholder="Optional public portal bio or shift note..."
              className="w-full bg-[#F8FAFC] border border-slate-300 focus:border-[#1D4ED8] focus:bg-white rounded-xl p-3 text-xs font-mono focus:outline-none"
            />
          </div>

          {savedMsg && (
            <div className="p-2.5 rounded-xl bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-mono flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>{savedMsg}</span>
            </div>
          )}

          {errorMsg && (
            <div className="p-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs font-mono">
              {errorMsg}
            </div>
          )}

          <div className="flex items-center justify-end gap-2.5 pt-2 border-t border-slate-100">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl border border-slate-200 bg-white hover:bg-slate-100 text-xs font-mono font-semibold text-slate-700 cursor-pointer"
            >
              Close
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 px-5 py-2 rounded-xl bg-[#1D4ED8] hover:bg-[#1E40AF] disabled:opacity-60 text-white text-xs font-mono font-bold uppercase tracking-wider cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              {saving ? 'Saving...' : 'Save Profile'}
            </button>
          </div>
        </form>
      </div>
      <DrishtiLoadingOverlay visible={loading || saving} label="Syncing Profile..." />
    </div>
  );
};
