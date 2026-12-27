import type { StageProps } from "./Robot";

export function direct(
  button: HTMLButtonElement, canvas: HTMLCanvasElement,
  showcase: boolean, demo: boolean, failed: () => void,
): {
  task(event: StageProps["event"]): void;
  pause(value: boolean): void;
  release(): void;
};
export function watchWork(
  button: HTMLButtonElement, host: HTMLElement | null, pause: (value: boolean) => void,
): () => void;
