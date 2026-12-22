export type Vec3 = readonly [number, number, number];

export type RigToneMapping = "linear" | "neutral" | "aces" | "agx";

export interface RigAmbient {
  color: string;
  intensity: number;
}

export interface RigBackdropStop {
  at: number;
  color: string;
}

export interface RigBackdropGlow {
  color: string;
  opacity?: number;
  center?: readonly [number, number];
  radius?: number;
}

export interface RigBackdrop {
  stops: readonly RigBackdropStop[];
  glow?: RigBackdropGlow;
  vignette?: number;
}

interface RigLightBase {
  color: string;
  intensity: number;
}

export interface RigDirectionalLight extends RigLightBase {
  type: "directional";
  direction: Vec3;
  castShadow?: boolean;
}

export interface RigPointLight extends RigLightBase {
  type: "point";
  position: Vec3;
  distance?: number;
  decay?: number;
}

export interface RigSpotLight extends RigLightBase {
  type: "spot";
  position: Vec3;
  direction: Vec3;
  angle: number;
  penumbra?: number;
  distance?: number;
  decay?: number;
  castShadow?: boolean;
}

export type RigLight = RigDirectionalLight | RigPointLight | RigSpotLight;

/**
 * Optional studio layer that recreates a Blender render rig in the viewer without
 * baking lights or the backdrop into the GLB. The model stays the canonical asset;
 * the rig is a separate, toggleable look layer.
 */
export interface ViewerRig {
  defaultOn?: boolean;
  toneMapping?: RigToneMapping;
  exposure?: number;
  bloom?: number;
  bloomThreshold?: number;
  saturation?: number;
  environmentIntensity?: number;
  ambient?: RigAmbient;
  backdrop?: RigBackdrop;
  lights?: readonly RigLight[];
}

// Values from postprocessing's ToneMappingMode enum. Converted at runtime via a
// numeric literal so the app does not need a direct postprocessing dependency.
export const RIG_TONE_MAPPING_MODES: Record<RigToneMapping, number> = {
  linear: 0,
  neutral: 8,
  aces: 6,
  agx: 7,
};
