export type ModelShape = "wide" | "tall" | "panorama";

export type CameraView = "hero" | "front" | "side" | "top";

export interface ViewerSettings {
  defaultView?: CameraView;
  exposure?: number;
  bloom?: number;
  bloomThreshold?: number;
  environmentIntensity?: number;
  heroDirection?: readonly [number, number, number];
  hideNodes?: readonly string[];
  frameNodes?: readonly string[];
  frameScale?: number;
}

export interface ModelEntry {
  slug: string;
  order: number;
  title: string;
  description: string;
  tags: readonly string[];
  shape: ModelShape;
  accent: string;
  bytes: number;
  assetUrl: string;
  thumbnailUrl: string;
  viewer: ViewerSettings;
}
