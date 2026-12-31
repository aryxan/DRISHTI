import { IntelligenceProvider } from './context/IntelligenceContext';
import { AppShell } from './components/AppShell';

export default function Investigation() {
  return <IntelligenceProvider><AppShell /></IntelligenceProvider>;
}
