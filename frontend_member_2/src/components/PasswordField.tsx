import { useState } from 'react';
import { Eye, EyeOff, Lock } from 'lucide-react';

export function PasswordField({
  value,
  onChange,
  placeholder = 'Enter your password',
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  const [visible, setVisible] = useState(false);
  const Icon = visible ? EyeOff : Eye;
  return (
    <div className="relative">
      <Lock className="w-4 h-4 text-slate-500 absolute left-3 top-1/2 -translate-y-1/2" />
      <input
        type={visible ? 'text' : 'password'}
        aria-label="Password"
        autoComplete="current-password"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        required
        placeholder={placeholder}
        className="w-full bg-[#F8FAFC] border border-slate-300 pl-9 pr-12 py-2 text-slate-900"
      />
      <button
        type="button"
        aria-label={visible ? 'Hide password' : 'Show password'}
        onClick={() => setVisible(!visible)}
        className="absolute top-0 right-0 h-full w-11 grid place-items-center text-slate-600 cursor-pointer"
      >
        <Icon size={17} />
      </button>
    </div>
  );
}
