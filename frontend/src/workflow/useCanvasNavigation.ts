import { useKeyPress } from "@xyflow/react";

// Keep React Flow in charge of the viewport, including pointer capture and pinch zoom.
const compactButtons = [0, 1, 2];

export function useCanvasNavigation(compact = false) {
  const hand = useKeyPress("Space", { actInsideInputWithModifier: false });
  return {
    // Fit View must be able to frame tall graphs, including 50-step projects.
    minZoom: 0.05,
    panOnDrag: compact ? compactButtons : true,
    selectionOnDrag: false,
    // One Space listener. The hand tool also works when a drag starts over a node.
    panActivationKeyCode: null,
    nodesDraggable: !hand,
    panOnScroll: hand,
    zoomOnScroll: true,
    zoomOnPinch: true,
    autoPanOnConnect: false,
    autoPanOnNodeDrag: false,
  };
}
