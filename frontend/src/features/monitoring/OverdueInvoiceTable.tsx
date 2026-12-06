import { Link } from "react-router-dom";
import { Badge } from "../../components/ui/Badge";
import { StatusBadge } from "../../components/ui/StatusBadge";
import { formatDate, formatPaise } from "../../lib/formatters";
import type { Invoice } from "../../types/invoice";
import type { MonitoringRules } from "../demo/demoStore";
import { RISK_VARIANT, daysOverdue, nextAction, outstanding, riskLevel } from "../receivables/recovery";
import type { TimelineInfo } from "../receivables/useRecoveryQueue";

export function OverdueInvoiceTable({ invoices, rules, timelines }: { invoices: Invoice[]; rules: MonitoringRules; timelines: TimelineInfo | null }) {
  const comms = (id: string) => timelines?.events.filter((e) => e.invoice.id === id && /^(VOICE_SESSION|OUTBOUND_CALL|FOLLOW_UP|REMINDER)/.test(e.event_type)).length;
  return (
    <div className="-mx-5 -mb-5 overflow-x-auto">
      <table className="w-full min-w-[1080px] text-left text-sm">
        <thead className="bg-page/70 text-xs text-muted">
          <tr>{["Customer", "Invoice", "Due date", "Days past due", "Outstanding", "Payment status", "Previous communications", "Resolution stage", "Risk", "Suggested next action"].map((h) => <th key={h} scope="col" className="px-4 py-2.5 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-line">
          {invoices.map((inv) => {
            const risk = riskLevel(inv);
            const n = comms(inv.id);
            return (
              <tr key={inv.id} className="hover:bg-page/50">
                <td className="max-w-44 truncate px-4 py-3 font-medium">{inv.customer_name}</td>
                <td className="px-4 py-3"><Link to={`/invoices/${encodeURIComponent(inv.id)}`} className="font-medium text-brand hover:underline">{inv.invoice_number}</Link></td>
                <td className="px-4 py-3 tabular-nums">{formatDate(inv.due_date)}</td>
                <td className="px-4 py-3 tabular-nums">{daysOverdue(inv)}</td>
                <td className="px-4 py-3 font-semibold tabular-nums">{formatPaise(outstanding(inv))}</td>
                <td className="px-4 py-3"><StatusBadge kind="payment" status={inv.payment_status} /></td>
                <td className="px-4 py-3 text-xs"><Link to={`/activity?invoice=${encodeURIComponent(inv.id)}`} className="text-brand hover:underline">{n === undefined ? "View timeline" : n === 0 ? "None recorded" : `${n} follow-up${n > 1 ? "s" : ""}`}</Link></td>
                <td className="px-4 py-3"><StatusBadge kind="workflow" status={inv.workflow_status} /></td>
                <td className="px-4 py-3"><Badge variant={RISK_VARIANT[risk]}>{risk}</Badge></td>
                <td className="px-4 py-3 text-[13px]">{nextAction(inv, rules.escalateAfterDays, rules.msmeReviewAfterDays)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
