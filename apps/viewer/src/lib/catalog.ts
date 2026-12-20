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
