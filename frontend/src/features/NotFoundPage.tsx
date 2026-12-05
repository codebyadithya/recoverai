import { Link } from "react-router-dom";
import { Compass } from "lucide-react";
import { PageContainer } from "../components/ui/PageContainer";
import { EmptyState } from "../components/ui/EmptyState";

export function NotFoundPage() {
  return (
    <PageContainer>
      <EmptyState
        icon={Compass}
        title="Page not found"
        description="The page you're looking for doesn't exist or has moved."
        action={<Link to="/" className="text-sm font-medium text-brand hover:underline">Back to overview</Link>}
      />
    </PageContainer>
  );
}
