import { ArrowLeft, Compass } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink } from "../components/primitives";
import { EmptyState } from "../components/states";

export function NotFound() {
  return (
    <>
      <PageHeader title="Page not found" />
      <EmptyState icon={<Compass />} title="This page does not exist" action={<ButtonLink to="/" icon={<ArrowLeft />}>Back to the dashboard</ButtonLink>}>
        Check the address, or use the navigation on the left.
      </EmptyState>
    </>
  );
}
