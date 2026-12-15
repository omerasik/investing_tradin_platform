import { AppShell } from "../components/app-shell";
import { EvidenceContext } from "../components/shell/evidence-context";
import { isSyntheticTerminalFixture, loadDashboardConfig } from "../dashboard-config";

export default function ProtectedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const config = loadDashboardConfig();
  return (
    <AppShell environment={config.environmentInfo} context={<EvidenceContext />} syntheticFixture={isSyntheticTerminalFixture()}>
      {children}
    </AppShell>
  );
}
