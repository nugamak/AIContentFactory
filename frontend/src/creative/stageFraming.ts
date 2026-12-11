import type { StagePoint } from "./types";

export const STAGE_LIMIT_METRES = 4;
const STAGE_DIAGONAL = 2 * Math.hypot(STAGE_LIMIT_METRES, STAGE_LIMIT_METRES);
const BOUNDARY_TOLERANCE_METRES = 1e-9;

type FramePosition = "inside" | "outside" | "behind";

export function horizontalFraming(camera: StagePoint, target: StagePoint, ratio: string, lensMm: number | null | undefined) {
  const [width = 0, height = 0] = ratio.split(":").map(Number);
  const dx = target.x - camera.x;
  const dz = target.z - camera.z;
  const distance = Math.hypot(dx, dz);
  if (!(width > 0 && height > 0 && lensMm && lensMm >= 1 && lensMm <= 1000 && distance > 0)) return null;

  const forward = {x: dx / distance, z: dz / distance};
  // Use the spherical sensor gate from the ShotPlan compiler for the selected output ratio.
  const halfWidthPerMetre = Math.min(36, 24 * width / height) / (2 * lensMm);
  // Put the far edge past all stage points. The existing SVG can then clip to the stage.
  const edge = (side: -1 | 1): StagePoint => ({
    x: camera.x + STAGE_DIAGONAL * (forward.x - side * forward.z * halfWidthPerMetre),
    z: camera.z + STAGE_DIAGONAL * (forward.z + side * forward.x * halfWidthPerMetre),
  });

  return {
    left: edge(-1),
    right: edge(1),
    position(point: StagePoint): FramePosition {
      const x = point.x - camera.x;
      const z = point.z - camera.z;
      const depth = x * forward.x + z * forward.z;
      if (depth <= BOUNDARY_TOLERANCE_METRES) return "behind";
      const lateral = z * forward.x - x * forward.z;
      return Math.abs(lateral) <= depth * halfWidthPerMetre + BOUNDARY_TOLERANCE_METRES ? "inside" : "outside";
    },
  };
}
