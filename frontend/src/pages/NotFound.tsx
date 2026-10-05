import { ArrowLeft, Compass } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { ButtonLink } from "../components/primitives";
import { EmptyState } from "../components/states";
import { useI18n } from "../i18n";

export function NotFound() {
  const { t } = useI18n();
  const x = t.notFound;
  return (
    <>
      <PageHeader title={x.title} />
      <EmptyState icon={<Compass />} title={x.heading} action={<ButtonLink to="/" icon={<ArrowLeft />}>{x.back}</ButtonLink>}>
        {x.text}
      </EmptyState>
    </>
  );
}
