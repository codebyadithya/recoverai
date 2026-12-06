import { useState } from "react";
import { Link } from "react-router-dom";
import { PageContainer } from "../../components/ui/PageContainer";
import { PageHeader } from "../../components/layout/PageHeader";
import { Card } from "../../components/ui/Card";
import { Button } from "../../components/ui/Button";
import { DemoModeLabel } from "../../components/ui/DemoModeLabel";
import { BackendStatus } from "../../components/shared/BackendStatus";
import { BrandWordmark } from "../../components/brand/BrandLogo";
import { API_BASE_URL } from "../../lib/api";
import { useDemo } from "../demo/demoStore";

export function SettingsPage() {
  const demo = useDemo();
  const [confirm, setConfirm] = useState(false);
  const [done, setDone] = useState(false);
  return (
    <PageContainer>
      <PageHeader title="Settings" description="Workspace information and demonstration preferences." />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Workspace">
          <BrandWordmark className="h-9" />
          <dl className="mt-4 divide-y divide-line text-sm">
            <div className="flex justify-between gap-3 py-2"><dt className="text-muted">Backend</dt><dd><BackendStatus compact /></dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="text-muted">API address</dt><dd className="truncate font-mono text-xs">{API_BASE_URL || "same origin"}</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="text-muted">Currency</dt><dd>INR (₹), Indian digit grouping</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="text-muted">Timezone</dt><dd>Asia/Kolkata (IST)</dd></div>
            <div className="flex justify-between gap-3 py-2"><dt className="text-muted">Sign-in</dt><dd className="text-muted">Not configured (local workspace)</dd></div>
          </dl>
        </Card>
        <Card title={<span className="flex items-center gap-2">Demonstration data <DemoModeLabel /></span>} description="Integrations, monitoring rules and MSME cases are frontend demonstrations stored only in this browser.">
          <ul className="space-y-1.5 text-sm">
            <li>Zoho Books: {demo.integrations["zoho-books"]?.status === "demo_connected" ? `demo connection (${demo.integrations["zoho-books"]?.orgName})` : "not connected"}</li>
            <li>Monitoring: reminder after {demo.rules.reminderAfterDays} days, MSME review after {demo.rules.msmeReviewAfterDays} days · <Link to="/monitoring" className="text-brand hover:underline">edit</Link></li>
            <li>Real invoices, voice sessions, analyses and tasks are stored by the backend and are not affected by a reset.</li>
          </ul>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            {!confirm ? <Button variant="outline" onClick={() => { setConfirm(true); setDone(false); }}>Reset demo data</Button> : (
              <><Button variant="danger" onClick={() => { demo.resetDemo(); setConfirm(false); setDone(true); }}>Confirm reset</Button><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button></>
            )}
            {done && <span role="status" className="text-xs font-medium text-success">Demo data reset</span>}
          </div>
        </Card>
      </div>
    </PageContainer>
  );
}
