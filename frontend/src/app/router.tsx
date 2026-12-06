import { createBrowserRouter } from "react-router-dom";
import type { RouteObject } from "react-router-dom";
import { AppLayout } from "../components/layout/AppLayout";
import { DashboardPage } from "../features/dashboard/DashboardPage";
import { InvoicesPage } from "../features/invoices/InvoicesPage";
import { InvoiceDetailPage } from "../features/invoices/InvoiceDetailPage";
import { VoiceSessionPage } from "../features/voice/VoiceSessionPage";
import { AnalysisDetailPage } from "../features/analysis/AnalysisDetailPage";
import { CallsPage } from "../features/calls/CallsPage";
import { AnalysisPage } from "../features/analysis/AnalysisPage";
import { TasksPage } from "../features/tasks/TasksPage";
import { ActivityPage } from "../features/activity/ActivityPage";
import { NotFoundPage } from "../features/NotFoundPage";
import { ReceivablesPage } from "../features/receivables/ReceivablesPage";
import { IntegrationsPage } from "../features/integrations/IntegrationsPage";
import { OverdueMonitoringPage } from "../features/monitoring/OverdueMonitoringPage";
import { MsmeSamadhaanPage } from "../features/msme/MsmeSamadhaanPage";
import { SettingsPage } from "../features/settings/SettingsPage";

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: "/", element: <DashboardPage /> },
      { path: "/receivables", element: <ReceivablesPage /> },
      { path: "/invoices", element: <InvoicesPage /> },
      { path: "/invoices/:invoiceId", element: <InvoiceDetailPage /> },
      { path: "/calls", element: <CallsPage /> },
      { path: "/calls/:sessionId", element: <VoiceSessionPage /> },
      { path: "/analysis", element: <AnalysisPage /> },
      { path: "/analysis/:analysisId", element: <AnalysisDetailPage /> },
      { path: "/tasks", element: <TasksPage /> },
      { path: "/activity", element: <ActivityPage /> },
      { path: "/integrations", element: <IntegrationsPage /> },
      { path: "/monitoring", element: <OverdueMonitoringPage /> },
      { path: "/msme", element: <MsmeSamadhaanPage /> },
      { path: "/settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

export const createAppRouter = () => createBrowserRouter(routes);
