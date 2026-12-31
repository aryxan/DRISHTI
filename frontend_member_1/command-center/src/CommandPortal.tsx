import { CommandCenterProvider } from './context/CommandCenterContext';
import { AppShell } from './components/AppShell';

export default function CommandPortal() {
  return <CommandCenterProvider><AppShell /></CommandCenterProvider>;
}
