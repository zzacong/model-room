import type { ViewerRig } from "./rig";

export type ModelShape = "wide" | "tall";

export type CameraView = "hero" | "front" | "side" | "top";

export interface ViewerSettings {
  defaultView?: CameraView;
  exposure?: number;
  bloom?: number;
  bloomThreshold?: number;
  environmentIntensity?: number;
  heroDirection?: readonly [number, number, number];
  hideNodes?: readonly string[];
  rig?: ViewerRig;
}

export interface ModelEntry {
  slug: string;
  title: string;
  description: string;
  tags: readonly string[];
  shape: ModelShape;
  accent: string;
  bytes: number;
  assetUrl: string;
  thumbnailUrl: string;
  ogImageUrl: string;
  viewer: ViewerSettings;
}
