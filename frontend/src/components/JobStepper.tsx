import { Check, X } from "lucide-react";
import { useI18n } from "../i18n";

export type StepState = "done" | "active" | "waiting" | "failed" | "pending";

export interface Step {
  key: string;
  label: string;
  state: StepState;
  detail?: string;
}

/**
 * The pipeline track: one hairline with a node per stage.
 * `compact` hides the labels (list rows); every node keeps an accessible name.
 */
export function JobStepper({ steps, compact = false, label }: {
  steps: Step[];
  compact?: boolean;
  label: string;
}) {
  const { t } = useI18n();
  const STATE_TEXT = t.enums.stepState;
  return (
    <ol className={`stepper${compact ? " stepper--compact" : ""}`} aria-label={label}>
      {steps.map((step, i) => {
        const prevDone = i > 0 && steps[i - 1]?.state === "done";
        return (
          <li
            key={step.key}
            className={`stepper__step is-${step.state}${prevDone ? " after-done" : ""}`}
            title={compact ? `${step.label}: ${STATE_TEXT[step.state]}${step.detail ? ` — ${step.detail}` : ""}` : undefined}
          >
            <span className="stepper__node" aria-hidden>
              {step.state === "done" ? <Check /> : step.state === "failed" ? <X /> : null}
            </span>
            <span className={compact ? "visually-hidden" : "stepper__label"}>
              {step.label}
              <span className="visually-hidden">: {STATE_TEXT[step.state]}</span>
            </span>
            {!compact && step.detail && <span className="stepper__detail">{step.detail}</span>}
          </li>
        );
      })}
    </ol>
  );
}

/** Builds steps for a job at `current` in the canonical pipeline order.
 *  `key` stays the canonical stage ID; `label` is only what is shown. */
export function stepsFor(pipeline: string[], current: string, state: StepState, label: (key: string) => string): Step[] {
  const index = pipeline.indexOf(current);
  return pipeline.map((key, i) => ({
    key,
    label: label(key),
    state: i < index ? "done" : i === index ? state : "pending",
  }));
}
