import { Check, X } from "lucide-react";

export type StepState = "done" | "active" | "waiting" | "failed" | "pending";

export interface Step {
  key: string;
  label: string;
  state: StepState;
  detail?: string;
}

const STATE_TEXT: Record<StepState, string> = {
  done: "done",
  active: "running",
  waiting: "waiting",
  failed: "failed",
  pending: "not started",
};

/**
 * The pipeline track: one hairline with a node per stage.
 * `compact` hides the labels (list rows); every node keeps an accessible name.
 */
export function JobStepper({ steps, compact = false, label = "Pipeline progress" }: {
  steps: Step[];
  compact?: boolean;
  label?: string;
}) {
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

/** Builds steps for a job at `current` in the canonical pipeline order. */
export function stepsFor(pipeline: string[], current: string, state: StepState): Step[] {
  const index = pipeline.indexOf(current);
  return pipeline.map((key, i) => ({
    key,
    label: key,
    state: i < index ? "done" : i === index ? state : "pending",
  }));
}
