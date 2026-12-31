import React, { useState } from 'react';
import { LoginModal } from './LoginModal';
import { ProfilePage } from './ProfilePage';
import { PortalFooter, PortalHeader, type PortalNavItem } from './PortalLayout';
import { SecurityAuditorView, type AuditorSubTab } from './SecurityAuditorView';
import { Activity, FileText, Mail, MessageSquare, ShieldAlert, UserPlus, Users } from 'lucide-react';

export const SecurityAuditorShell: React.FC = () => {
  const [activeTab, setActiveTab] = useState<AuditorSubTab>('users');
  const [pendingCount, setPendingCount] = useState<number>(0);
  const [isLoginModalOpen, setIsLoginModalOpen] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);

  const navItems: PortalNavItem[] = [
    { id: 'users', label: 'User Management', icon: Users },
    {
      id: 'pending',
      label: 'Access Requests',
      icon: UserPlus,
      badge: pendingCount > 0 ? pendingCount : undefined,
    },
    { id: 'attempts', label: 'Login Activity', icon: Activity },
    { id: 'audit', label: 'Audit Logs', icon: FileText },
    { id: 'messages', label: 'Messages', icon: MessageSquare },
    { id: 'email', label: 'Email', icon: Mail },
    { id: 'complaints', label: 'Complaints', icon: ShieldAlert },
  ];

  return (
    <div className="sa-shell min-h-screen flex flex-col bg-[#F3F6FA] text-[#172C41] selection:bg-[#175999]/15 selection:text-[#175999]">
      <PortalHeader
        moduleName="Security Auditor"
        navItems={navItems}
        activeNavId={activeTab}
        onSelectNav={(id) => setActiveTab(id as AuditorSubTab)}
        onOpenLogin={() => setIsLoginModalOpen(true)}
        onOpenProfile={() => setIsProfileOpen(true)}
      />

      {/* Main Content Container */}
      <main
        id="main-content"
        className="flex-1 w-full max-w-[1600px] mx-auto px-4 sm:px-6 lg:px-8 py-6 lg:py-8"
      >
        <SecurityAuditorView
          activeTab={activeTab}
          onTabChange={setActiveTab}
          onPendingCountChange={setPendingCount}
          onOpenAuth={() => setIsLoginModalOpen(true)}
        />
      </main>

      <PortalFooter
        navLinks={[
          { label: 'User Management', onClick: () => setActiveTab('users') },
          { label: 'Access Requests', onClick: () => setActiveTab('pending') },
          { label: 'Login Activity', onClick: () => setActiveTab('attempts') },
          { label: 'Audit Logs', onClick: () => setActiveTab('audit') },
          { label: 'Messages', onClick: () => setActiveTab('messages') },
          { label: 'Email', onClick: () => setActiveTab('email') },
          { label: 'Complaints', onClick: () => setActiveTab('complaints') },
          { label: 'My Profile', onClick: () => setIsProfileOpen(true) },
        ]}
      />

      <LoginModal
        isOpen={isLoginModalOpen}
        onClose={() => setIsLoginModalOpen(false)}
      />
      <ProfilePage
        isOpen={isProfileOpen}
        onClose={() => setIsProfileOpen(false)}
      />
    </div>
  );
};
