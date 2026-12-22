import {
  Component,
  type ComponentProps,
  Suspense,
  type ComponentRef,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, useAnimations, useGLTF, useProgress } from "@react-three/drei";
import { Bloom, EffectComposer, HueSaturation, ToneMapping } from "@react-three/postprocessing";
import { Link } from "@tanstack/react-router";
import {
  ArrowLeft,
  Download,
  Maximize2,
  Minimize2,
  Orbit as OrbitIcon,
  RotateCcw,
  Sun,
} from "lucide-react";
import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import type { CameraView, ModelEntry } from "#/lib/catalog";
import { formatBytes } from "#/lib/format";
import {
  RIG_TONE_MAPPING_MODES,
  type RigBackdrop,
  type RigDirectionalLight,
  type RigLight,
  type RigPointLight,
  type RigSpotLight,
  type RigToneMapping,
  type ViewerRig,
} from "#/lib/rig";
import { ViewerPlacard } from "./ViewerPlacard";

const FOV = 32;
const CAMERA_VIEWS: ReadonlyArray<{ id: CameraView; label: string; key: string }> = [
  { id: "hero", label: "Hero", key: "1" },
  { id: "front", label: "Front", key: "2" },
  { id: "side", label: "Side", key: "3" },
  { id: "top", label: "Top", key: "4" },
];
const VIEW_DIRECTIONS: Record<CameraView, readonly [number, number, number]> = {
  hero: [0.68, 0.24, 1],
  front: [0, 0.07, 1],
  side: [1, 0.07, 0.1],
  top: [0.001, 1, 0.2],
};

const STAGE_BACKDROP_VERTEX = /* glsl */ `
void main() {
  gl_Position = vec4(position.xy, 0.0, 1.0);
}
`;

// Mirrors .viewer-stage-bg in styles.css. It has to render inside WebGL: Chromium
// on macOS clips bloom's low-alpha tail on a transparent canvas with non-sRGB
// display profiles (pmndrs/postprocessing#475), which reads as a hard halo edge.
const STAGE_BACKDROP_FRAGMENT = /* glsl */ `
precision highp float;
uniform vec2 uResolution;

vec3 srgbToLinear(vec3 color) {
  return mix(color / 12.92, pow((color + 0.055) / 1.055, vec3(2.4)), step(0.04045, color));
}

void main() {
  vec2 p = vec2(gl_FragCoord.x / uResolution.x, 1.0 - gl_FragCoord.y / uResolution.y);

  vec3 center = vec3(43.0, 46.0, 54.0) / 255.0;
  vec3 middle = vec3(27.0, 29.0, 35.0) / 255.0;
  vec3 edge = vec3(16.0, 17.0, 20.0) / 255.0;
  float d = length((p - vec2(0.5, 0.44)) / vec2(0.88, 0.74));
  vec3 color = d < 0.46
    ? mix(center, middle, d / 0.46)
    : mix(middle, edge, clamp((d - 0.46) / 0.54, 0.0, 1.0));

  float vignette = length((p - vec2(0.5, 0.48)) / vec2(0.5, 0.52));
  color *= 1.0 - clamp((vignette - 0.4) / 0.6, 0.0, 1.0) * 0.42;

#ifdef STAGE_HDR
  // The bloom pipeline tone-maps the whole frame with AGX, so lift the linear
  // value back to the display level the CSS gradient had.
  color = srgbToLinear(color) * STAGE_HDR_GAIN;
#endif

  gl_FragColor = vec4(color, 1.0);
}
`;

const STAGE_HDR_GAIN = 2.0;

const RIG_BACKDROP_FRAGMENT = /* glsl */ `
precision highp float;
uniform vec2 uResolution;
uniform vec3 uStops[12];
uniform float uPositions[12];
uniform int uStopCount;
uniform vec3 uGlowColor;
uniform float uGlowOpacity;
uniform vec2 uGlowCenter;
uniform float uGlowRadius;
uniform float uVignette;

vec3 sampleRamp(float t) {
  vec3 color = uStops[0];
  for (int i = 1; i < 12; i++) {
    if (i >= uStopCount) break;
    if (t <= uPositions[i]) {
      float span = max(uPositions[i] - uPositions[i - 1], 1e-5);
      float f = clamp((t - uPositions[i - 1]) / span, 0.0, 1.0);
      return mix(uStops[i - 1], uStops[i], f);
    }
    color = uStops[i];
  }
  return color;
}

void main() {
  vec2 uv = gl_FragCoord.xy / uResolution;
  vec3 color = sampleRamp(uv.y);

  if (uGlowOpacity > 0.0) {
    float aspect = uResolution.x / max(uResolution.y, 1.0);
    vec2 offset = (uv - uGlowCenter) * vec2(aspect, 1.0);
    float glow = 1.0 - smoothstep(0.0, uGlowRadius, length(offset));
    color = mix(color, uGlowColor, clamp(glow * uGlowOpacity, 0.0, 1.0));
  }

  if (uVignette > 0.0) {
    float vignette = smoothstep(0.35, 0.9, length((uv - 0.5) * vec2(1.0, 0.8)));
    color *= 1.0 - vignette * uVignette;
  }

  gl_FragColor = vec4(color, 1.0);
}
`;

const DEFAULT_RIG_BACKDROP: RigBackdrop = {
  stops: [
    { at: 0, color: "#101114" },
    { at: 0.35, color: "#181a1f" },
    { at: 0.56, color: "#1b1d23" },
    { at: 0.8, color: "#24272e" },
    { at: 1, color: "#2b2e36" },
  ],
  vignette: 0.3,
};

interface ViewerLook {
  exposure: number;
  bloom: number;
  bloomThreshold: number;
  saturation: number;
  environmentIntensity: number;
  toneMapping: RigToneMapping;
  usesComposer: boolean;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  return reduced;
}

function useFullscreen(target: React.RefObject<HTMLElement | null>) {
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [supported, setSupported] = useState(false);

  useEffect(() => {
    setSupported(Boolean(document.fullscreenEnabled));
    const update = () => setIsFullscreen(Boolean(document.fullscreenElement));
    update();
    document.addEventListener("fullscreenchange", update);
    return () => document.removeEventListener("fullscreenchange", update);
  }, []);

  const toggle = useCallback(() => {
    const element = target.current;
    if (!element) return;
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else {
      void element.requestFullscreen().catch(() => undefined);
    }
  }, [target]);

  return { isFullscreen, supported, toggle };
}

export default function ModelViewer({
  model,
  onReady,
}: {
  model: ModelEntry;
  onReady?: () => void;
}) {
  const pageRef = useRef<HTMLElement>(null);
  const defaultView = model.viewer.defaultView ?? "hero";
  const [view, setView] = useState<CameraView>(defaultView);
  const [spin, setSpin] = useState(false);
  const [resetKey, setResetKey] = useState(0);
  const [sceneReady, setSceneReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const reducedMotion = useReducedMotion();
  const {
    isFullscreen,
    supported: fullscreenSupported,
    toggle: toggleFullscreen,
  } = useFullscreen(pageRef);
  const { active, progress } = useProgress();
  const rig = model.viewer.rig;
  const hasRig = rig !== undefined;
  const [rigOn, setRigOn] = useState(rig?.defaultOn ?? true);
  const rigActive = hasRig && rigOn;
  const viewerBloom = model.viewer.bloom ?? 0;
  const viewerToneMapping: RigToneMapping = viewerBloom > 0 ? "agx" : "aces";
  const look: ViewerLook = {
    exposure:
      rigActive && rig?.exposure !== undefined ? rig.exposure : (model.viewer.exposure ?? 1),
    bloom: rigActive && rig?.bloom !== undefined ? rig.bloom : viewerBloom,
    bloomThreshold:
      rigActive && rig?.bloomThreshold !== undefined
        ? rig.bloomThreshold
        : (model.viewer.bloomThreshold ?? 0.85),
    saturation: rigActive ? (rig?.saturation ?? 0) : 0,
    environmentIntensity:
      rigActive && rig?.environmentIntensity !== undefined
        ? rig.environmentIntensity
        : (model.viewer.environmentIntensity ?? 0.85),
    toneMapping: rigActive ? (rig?.toneMapping ?? "neutral") : viewerToneMapping,
    usesComposer: hasRig || viewerBloom > 0,
  };

  const markReady = useCallback(() => {
    setSceneReady(true);
    onReady?.();
  }, [onReady]);

  const markFailed = useCallback(() => {
    setFailed(true);
  }, []);

  const selectView = useCallback((nextView: CameraView) => {
    setView(nextView);
    setSpin(false);
  }, []);

  const resetView = useCallback(() => {
    setView(defaultView);
    setSpin(false);
    setResetKey((value) => value + 1);
  }, [defaultView]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const target = event.target;
      if (
        target instanceof HTMLElement &&
        ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
      ) {
        return;
      }

      const matched = CAMERA_VIEWS.find((entry) => entry.key === event.key);
      if (matched) {
        event.preventDefault();
        selectView(matched.id);
      } else if (event.key.toLowerCase() === "r") {
        event.preventDefault();
        resetView();
      } else if (event.key.toLowerCase() === "l" && hasRig) {
        event.preventDefault();
        setRigOn((value) => !value);
      } else if (event.key.toLowerCase() === "f" && fullscreenSupported) {
        event.preventDefault();
        toggleFullscreen();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [fullscreenSupported, hasRig, resetView, selectView, toggleFullscreen]);

  const percent = clamp(Math.round(progress), 0, 100);
  const spinning = spin && !reducedMotion;
  const loaded = sceneReady || failed;

  return (
    <main className="viewer-page" ref={pageRef} aria-busy={!loaded}>
      <div className="viewer-stage-bg" aria-hidden="true" />

      <div
        className="viewer-canvas"
        role="region"
        aria-label={`Interactive 3D viewer for ${model.title}. Drag to orbit, scroll or pinch to zoom, and use the view buttons to reframe.`}
      >
        <ViewerBoundary model={model} onError={markFailed}>
          <Canvas
            dpr={[1, 1.75]}
            camera={{ fov: FOV, near: 0.01, far: 1000, position: [0, 0, 5] }}
            shadows={hasRig}
            gl={{
              antialias: true,
              alpha: false,
              powerPreference: "high-performance",
              toneMapping: look.usesComposer ? THREE.NoToneMapping : THREE.ACESFilmicToneMapping,
              toneMappingExposure: look.exposure,
            }}
            onCreated={({ gl }) => gl.setClearColor(0x101114, 1)}
          >
            {rigActive ? (
              <RigBackdrop spec={rig?.backdrop ?? DEFAULT_RIG_BACKDROP} />
            ) : (
              <StageBackdrop hdr={look.usesComposer} />
            )}
            <Suspense fallback={null}>
              <SceneContents
                model={model}
                view={view}
                spin={spinning}
                reducedMotion={reducedMotion}
                resetKey={resetKey}
                onReady={markReady}
                rig={rigActive ? rig : undefined}
                look={look}
              />
            </Suspense>
          </Canvas>
        </ViewerBoundary>
      </div>

      <header className="viewer-top">
        <Link className="viewer-pill viewer-back" to="/" hash="collection">
          <ArrowLeft size={17} aria-hidden="true" />
          <span>All scenes</span>
        </Link>
        <div className="viewer-top__actions">
          {hasRig ? (
            <button
              className="viewer-pill viewer-pill--studio"
              type="button"
              aria-pressed={rigOn}
              aria-label={rigOn ? "Turn studio lighting off" : "Turn studio lighting on"}
              title={
                rigOn ? "Studio lighting on — turn off (L)" : "Studio lighting off — turn on (L)"
              }
              onClick={() => setRigOn((value) => !value)}
            >
              <Sun size={16} aria-hidden="true" />
              <span>Studio</span>
            </button>
          ) : null}
          <a
            className="viewer-pill"
            href={model.assetUrl}
            download={`${model.slug}.glb`}
            aria-label={`Download ${model.title} as a GLB file (${formatBytes(model.bytes)})`}
          >
            <Download size={16} aria-hidden="true" />
            <span>GLB</span>
            <span className="viewer-pill__size">{formatBytes(model.bytes)}</span>
          </a>
          {fullscreenSupported ? (
            <button
              className="viewer-pill viewer-pill--icon"
              type="button"
              onClick={toggleFullscreen}
              aria-label={isFullscreen ? "Exit fullscreen" : "Enter fullscreen"}
              title={isFullscreen ? "Exit fullscreen (F)" : "Enter fullscreen (F)"}
            >
              {isFullscreen ? (
                <Minimize2 size={17} aria-hidden="true" />
              ) : (
                <Maximize2 size={17} aria-hidden="true" />
              )}
            </button>
          ) : null}
        </div>
      </header>

      <ViewerPlacard model={model} />

      <div className="viewer-dock-wrap">
        <p className="viewer-hint">
          <span className="viewer-hint__pointer">
            Drag to orbit, scroll to zoom, right-drag to pan
          </span>
          <span className="viewer-hint__touch">Drag to orbit, pinch to zoom</span>
        </p>
        <div className="viewer-dock" role="toolbar" aria-label="Viewer controls">
          <div className="viewer-dock__views" role="group" aria-label="Camera view">
            {CAMERA_VIEWS.map((entry) => (
              <button
                key={entry.id}
                type="button"
                className="viewer-dock__button"
                aria-pressed={view === entry.id}
                title={`${entry.label} view (${entry.key})`}
                onClick={() => selectView(entry.id)}
              >
                {entry.label}
              </button>
            ))}
          </div>
          <span className="viewer-dock__divider" aria-hidden="true" />
          <button
            type="button"
            className="viewer-dock__button viewer-dock__button--icon"
            aria-pressed={spinning}
            aria-label="Spin (auto-rotate)"
            disabled={reducedMotion}
            title={
              reducedMotion
                ? "Auto-rotate is off because reduced motion is enabled"
                : "Toggle auto-rotate"
            }
            onClick={() => setSpin((value) => !value)}
          >
            <OrbitIcon size={17} aria-hidden="true" />
            <span>Spin</span>
          </button>
          <button
            type="button"
            className="viewer-dock__button viewer-dock__button--icon"
            aria-label="Reset view"
            title="Reset view (R)"
            onClick={resetView}
          >
            <RotateCcw size={16} aria-hidden="true" />
            <span>Reset</span>
          </button>
        </div>
      </div>

      <div className={`viewer-loader${loaded ? " is-ready" : ""}`} aria-hidden={loaded}>
        <div
          className="viewer-loader__backdrop"
          style={{ backgroundImage: `url(${model.thumbnailUrl})` }}
        />
        <div className="viewer-loader__content" role="status" aria-live="polite">
          <p className="viewer-loader__title">{model.title}</p>
          <div className="viewer-loader__progress">
            <span>{active ? "Loading geometry…" : "Preparing the room…"}</span>
            <span className="viewer-loader__percent" aria-hidden="true">
              {active ? `${percent}%` : ""}
            </span>
          </div>
          <div
            className={`viewer-loader__track${active ? " is-active" : ""}`}
            role="progressbar"
            aria-label="Loading model"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={active ? percent : undefined}
          >
            {active ? (
              <span style={{ transform: `scaleX(${Math.max(0.03, percent / 100)})` }} />
            ) : null}
          </div>
        </div>
      </div>
    </main>
  );
}

function StageBackdrop({ hdr }: { hdr: boolean }) {
  const size = useThree((state) => state.size);
  const material = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: STAGE_BACKDROP_VERTEX,
        fragmentShader: STAGE_BACKDROP_FRAGMENT,
        defines: hdr ? { STAGE_HDR: 1, STAGE_HDR_GAIN: STAGE_HDR_GAIN.toFixed(2) } : {},
        uniforms: {
          uResolution: { value: new THREE.Vector2(size.width, size.height) },
        },
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
      }),
    [hdr, size.height, size.width],
  );

  useEffect(() => () => material.dispose(), [material]);

  return (
    <mesh frustumCulled={false} renderOrder={-1000} material={material}>
      <planeGeometry args={[2, 2]} />
    </mesh>
  );
}

function RigBackdrop({ spec }: { spec: RigBackdrop }) {
  const size = useThree((state) => state.size);
  const material = useMemo(() => {
    const colors = Array.from({ length: 12 }, (_, index) => {
      const stop = spec.stops[Math.min(index, spec.stops.length - 1)];
      return new THREE.Color(stop.color);
    });
    const positions = Array.from({ length: 12 }, (_, index) => {
      const stop = spec.stops[Math.min(index, spec.stops.length - 1)];
      return stop.at;
    });
    const glow = spec.glow;
    const glowCenter = glow?.center ?? [0.5, 0.5];
    return new THREE.ShaderMaterial({
      vertexShader: STAGE_BACKDROP_VERTEX,
      fragmentShader: RIG_BACKDROP_FRAGMENT,
      uniforms: {
        uResolution: { value: new THREE.Vector2(size.width, size.height) },
        uStops: { value: colors },
        uPositions: { value: positions },
        uStopCount: { value: spec.stops.length },
        uGlowColor: { value: new THREE.Color(glow?.color ?? "#000000") },
        uGlowOpacity: { value: glow?.opacity ?? 0 },
        uGlowCenter: { value: new THREE.Vector2(glowCenter[0], glowCenter[1]) },
        uGlowRadius: { value: glow?.radius ?? 0.4 },
        uVignette: { value: spec.vignette ?? 0 },
      },
      depthTest: false,
      depthWrite: false,
      toneMapped: false,
    });
  }, [size.height, size.width, spec]);

  useEffect(() => () => material.dispose(), [material]);

  return (
    <mesh frustumCulled={false} renderOrder={-1000} material={material}>
      <planeGeometry args={[2, 2]} />
    </mesh>
  );
}

function DirectionalRigLight({
  light,
  center,
  radius,
}: {
  light: RigDirectionalLight;
  center: THREE.Vector3;
  radius: number;
}) {
  const lightRef = useRef<THREE.DirectionalLight>(null);
  const target = useMemo(() => new THREE.Object3D(), []);

  useLayoutEffect(() => {
    const node = lightRef.current;
    if (!node) return;
    const direction = new THREE.Vector3(...light.direction).normalize();
    const distance = radius * 4 + 1;
    node.position.copy(center).addScaledVector(direction, -distance);
    target.position.copy(center);
    target.updateMatrixWorld();
    node.target = target;
    if (!light.castShadow) return;
    const camera = node.shadow.camera;
    const extent = radius * 1.25;
    camera.left = -extent;
    camera.right = extent;
    camera.top = extent;
    camera.bottom = -extent;
    camera.near = 0.05;
    camera.far = distance * 2 + radius * 2;
    camera.updateProjectionMatrix();
    node.shadow.mapSize.set(2048, 2048);
    node.shadow.bias = -0.0005;
    node.shadow.normalBias = 0.02;
  }, [center, light.castShadow, light.direction, radius, target]);

  return (
    <>
      <directionalLight
        ref={lightRef}
        color={light.color}
        intensity={light.intensity}
        castShadow={Boolean(light.castShadow)}
      />
      <primitive object={target} />
    </>
  );
}

function PointRigLight({ light }: { light: RigPointLight }) {
  return (
    <pointLight
      color={light.color}
      intensity={light.intensity}
      position={[light.position[0], light.position[1], light.position[2]]}
      distance={light.distance ?? 0}
      decay={light.decay ?? 2}
    />
  );
}

function SpotRigLight({
  light,
  center,
  radius,
}: {
  light: RigSpotLight;
  center: THREE.Vector3;
  radius: number;
}) {
  const lightRef = useRef<THREE.SpotLight>(null);
  const target = useMemo(() => new THREE.Object3D(), []);

  useLayoutEffect(() => {
    const node = lightRef.current;
    if (!node) return;
    const position = new THREE.Vector3(...light.position);
    const direction = new THREE.Vector3(...light.direction).normalize();
    target.position.copy(position).addScaledVector(direction, 10);
    target.updateMatrixWorld();
    node.target = target;
    if (!light.castShadow) return;
    const distance = position.distanceTo(center);
    const camera = node.shadow.camera;
    camera.near = Math.max(0.05, distance - radius * 2.5);
    camera.far = distance + radius * 3.5;
    camera.updateProjectionMatrix();
    node.shadow.mapSize.set(2048, 2048);
    node.shadow.bias = -0.0005;
    node.shadow.normalBias = 0.02;
  }, [center, light.castShadow, light.direction, light.position, radius, target]);

  return (
    <>
      <spotLight
        ref={lightRef}
        color={light.color}
        intensity={light.intensity}
        position={[light.position[0], light.position[1], light.position[2]]}
        angle={THREE.MathUtils.degToRad(light.angle)}
        penumbra={light.penumbra ?? 0.5}
        distance={light.distance ?? 0}
        decay={light.decay ?? 2}
        castShadow={Boolean(light.castShadow)}
      />
      <primitive object={target} />
    </>
  );
}

function LightRig({
  lights,
  center,
  radius,
}: {
  lights: readonly RigLight[];
  center: THREE.Vector3;
  radius: number;
}) {
  return (
    <>
      {lights.map((light, index) => {
        if (light.type === "directional") {
          return <DirectionalRigLight key={index} light={light} center={center} radius={radius} />;
        }
        if (light.type === "point") return <PointRigLight key={index} light={light} />;
        return <SpotRigLight key={index} light={light} center={center} radius={radius} />;
      })}
    </>
  );
}

function StudioEnvironment({ intensity }: { intensity: number }) {
  const gl = useThree((state) => state.gl);
  const scene = useThree((state) => state.scene);

  useEffect(() => {
    const pmrem = new THREE.PMREMGenerator(gl);
    const environmentScene = new RoomEnvironment();
    const target = pmrem.fromScene(environmentScene, 0.04);
    scene.environment = target.texture;
    scene.environmentIntensity = intensity;

    return () => {
      scene.environment = null;
      target.dispose();
      environmentScene.dispose();
      pmrem.dispose();
    };
  }, [gl, scene, intensity]);

  useEffect(() => {
    scene.environmentIntensity = intensity;
  }, [intensity, scene]);

  return null;
}

function disposeModel(root: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();

  root.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    if (object.geometry) geometries.add(object.geometry);
    const meshMaterials = Array.isArray(object.material) ? object.material : [object.material];
    for (const material of meshMaterials) materials.add(material);
  });

  for (const material of materials) {
    for (const value of Object.values(material)) {
      if (value instanceof THREE.Texture) value.dispose();
    }
    material.dispose();
  }
  for (const geometry of geometries) geometry.dispose();
}

function computeVisibleBounds(root: THREE.Object3D) {
  root.updateWorldMatrix(true, true);
  const box = new THREE.Box3();
  const meshBox = new THREE.Box3();

  const visit = (object: THREE.Object3D) => {
    if (!object.visible) return;
    if (object instanceof THREE.Mesh && object.geometry) {
      if (!object.geometry.boundingBox) object.geometry.computeBoundingBox();
      if (object.geometry.boundingBox) {
        meshBox.copy(object.geometry.boundingBox).applyMatrix4(object.matrixWorld);
        box.union(meshBox);
      }
    }
    for (const child of object.children) visit(child);
  };

  visit(root);
  if (box.isEmpty()) box.set(new THREE.Vector3(-1, -1, -1), new THREE.Vector3(1, 1, 1));

  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const radius = Math.max(size.length() / 2, 0.001);
  const corners: THREE.Vector3[] = [];
  for (const x of [box.min.x, box.max.x]) {
    for (const y of [box.min.y, box.max.y]) {
      for (const z of [box.min.z, box.max.z]) {
        corners.push(new THREE.Vector3(x, y, z));
      }
    }
  }
  return { center, radius, corners };
}

function SceneContents({
  model,
  view,
  spin,
  reducedMotion,
  resetKey,
  onReady,
  rig,
  look,
}: {
  model: ModelEntry;
  view: CameraView;
  spin: boolean;
  reducedMotion: boolean;
  resetKey: number;
  onReady: () => void;
  rig: ViewerRig | undefined;
  look: ViewerLook;
}) {
  const gltf = useGLTF(model.assetUrl);
  const { actions, mixer } = useAnimations(gltf.animations, gltf.scene);
  const gl = useThree((state) => state.gl);
  const camera = useThree((state) => state.camera);
  const controlsRef = useRef<ComponentRef<typeof OrbitControls>>(null);
  const goalRef = useRef<{ position: THREE.Vector3; target: THREE.Vector3; snap: boolean } | null>(
    null,
  );
  const size = useThree((state) => state.size);
  const width = size.width;
  const height = size.height;
  const hideNodesKey = (model.viewer.hideNodes ?? []).join("|");

  useEffect(() => {
    const root = gltf.scene;
    return () => {
      disposeModel(root);
      useGLTF.clear(model.assetUrl);
    };
  }, [gltf.scene, model.assetUrl]);

  const hasAnimation = gltf.animations.length > 0;

  useEffect(() => {
    if (!hasAnimation) return;
    for (const action of Object.values(actions)) action?.play();
  }, [actions, hasAnimation]);

  useEffect(() => {
    // Clips loop from their own keyframes; reduced motion holds the opening pose.
    mixer.timeScale = reducedMotion ? 0 : 1;
    if (reducedMotion) mixer.setTime(0);
  }, [mixer, reducedMotion]);

  useEffect(() => {
    const frame = requestAnimationFrame(() => onReady());
    return () => cancelAnimationFrame(frame);
  }, [onReady]);

  useEffect(() => {
    gl.toneMappingExposure = look.exposure;
  }, [gl, look.exposure]);

  const { scene: displayScene, bounds } = useMemo(() => {
    const root = gltf.scene;
    const hidePrefixes = hideNodesKey ? hideNodesKey.split("|") : [];
    root.traverse((object) => {
      if (object.name && hidePrefixes.some((prefix) => object.name.startsWith(prefix))) {
        object.visible = false;
      }
      if (!(object instanceof THREE.Mesh)) return;
      const materials = Array.isArray(object.material) ? object.material : [object.material];
      for (const material of materials) {
        // Blender exports store the browser-safe linear base colour here. glTF omits
        // baseColorFactor when it is white, which would wash out tinted cloth.
        const hint = material.userData.glb_base as unknown;
        if (
          Array.isArray(hint) &&
          hint.length === 3 &&
          hint.every((channel) => typeof channel === "number" && Number.isFinite(channel)) &&
          "color" in material &&
          material.color instanceof THREE.Color
        ) {
          material.color.setRGB(hint[0], hint[1], hint[2]);
          if (material instanceof THREE.MeshPhysicalMaterial) {
            material.sheen = Math.min(material.sheen, 0.08);
          }
        }
      }
    });
    return { scene: root, bounds: computeVisibleBounds(root) };
  }, [gltf.scene, hideNodesKey]);

  useEffect(() => {
    const castsShadows = rig !== undefined;
    displayScene.traverse((object) => {
      if (!(object instanceof THREE.Mesh)) return;
      object.castShadow = castsShadows;
      object.receiveShadow = castsShadows;
    });
  }, [displayScene, rig]);

  const lastAspect = useRef<number | null>(null);
  const hasFramed = useRef(false);

  useEffect(() => {
    if (width <= 0 || height <= 0) return;
    const perspective = camera as THREE.PerspectiveCamera;
    const aspect = width / height;
    const aspectChanged =
      lastAspect.current !== null && Math.abs(lastAspect.current - aspect) > 0.002;
    lastAspect.current = aspect;

    perspective.aspect = aspect;
    perspective.near = Math.max(bounds.radius / 200, 0.001);
    perspective.far = Math.max(bounds.radius * 200, 20);
    perspective.updateProjectionMatrix();

    // A browser bar or split pane can change the aspect ratio at any time. Keep
    // the user's current orbit and target instead of snapping back to a preset.
    if (aspectChanged && hasFramed.current) {
      goalRef.current = null;
      return;
    }

    const snap = !hasFramed.current || reducedMotion;
    const heroDirection = model.viewer.heroDirection ?? VIEW_DIRECTIONS.hero;
    const direction = new THREE.Vector3(
      ...(view === "hero" ? heroDirection : VIEW_DIRECTIONS[view]),
    ).normalize();
    const towardCamera = direction;
    const forward = direction.clone().negate();
    const upHint = view === "top" ? new THREE.Vector3(0, 0, -1) : new THREE.Vector3(0, 1, 0);
    const right = new THREE.Vector3().crossVectors(upHint, forward).normalize();
    const up = new THREE.Vector3().crossVectors(forward, right).normalize();

    const verticalFov = THREE.MathUtils.degToRad(FOV);
    const horizontalFov = 2 * Math.atan(Math.tan(verticalFov / 2) * aspect);
    const tanVertical = Math.tan(verticalFov / 2);
    const tanHorizontal = Math.tan(horizontalFov / 2);

    let distance = 0;
    for (const corner of bounds.corners) {
      const relative = corner.clone().sub(bounds.center);
      const lateralX = Math.abs(relative.dot(right)) / tanHorizontal;
      const lateralY = Math.abs(relative.dot(up)) / tanVertical;
      distance = Math.max(distance, relative.dot(towardCamera) + Math.max(lateralX, lateralY));
    }
    distance = Math.max(distance * 1.08, bounds.radius * 0.6);

    goalRef.current = {
      position: bounds.center.clone().addScaledVector(direction, distance),
      target: bounds.center.clone(),
      snap,
    };
    hasFramed.current = true;
  }, [bounds, camera, height, model.viewer.heroDirection, reducedMotion, resetKey, view, width]);

  useFrame((_, delta) => {
    const goal = goalRef.current;
    const controls = controlsRef.current;
    if (!goal || !controls) return;

    if (goal.snap) {
      camera.position.copy(goal.position);
      controls.target.copy(goal.target);
      controls.update();
      goalRef.current = null;
      return;
    }

    const alpha = 1 - Math.exp(-Math.min(delta, 0.05) * 6.5);
    camera.position.lerp(goal.position, alpha);
    controls.target.lerp(goal.target, alpha);

    if (
      camera.position.distanceToSquared(goal.position) < 1e-8 &&
      controls.target.distanceToSquared(goal.target) < 1e-8
    ) {
      camera.position.copy(goal.position);
      controls.target.copy(goal.target);
      goalRef.current = null;
    }
    controls.update();
  });

  const composerMode = RIG_TONE_MAPPING_MODES[look.toneMapping] as ComponentProps<
    typeof ToneMapping
  >["mode"];

  return (
    <>
      <StudioEnvironment intensity={look.environmentIntensity} />
      {rig?.ambient ? (
        <ambientLight color={rig.ambient.color} intensity={rig.ambient.intensity} />
      ) : null}
      {rig?.lights ? (
        <LightRig lights={rig.lights} center={bounds.center} radius={bounds.radius} />
      ) : null}
      <primitive object={displayScene} />
      <OrbitControls
        ref={controlsRef}
        makeDefault
        enableDamping
        dampingFactor={0.08}
        rotateSpeed={0.72}
        zoomSpeed={0.85}
        panSpeed={0.85}
        minDistance={bounds.radius * 0.28}
        maxDistance={bounds.radius * 12}
        maxPolarAngle={Math.PI * 0.96}
        autoRotate={spin}
        autoRotateSpeed={0.75}
        onStart={() => {
          goalRef.current = null;
        }}
      />
      {look.usesComposer ? (
        <EffectComposer multisampling={4}>
          {look.bloom > 0 ? (
            <Bloom
              intensity={look.bloom}
              luminanceThreshold={look.bloomThreshold}
              luminanceSmoothing={0.22}
              mipmapBlur
              radius={0.72}
            />
          ) : null}
          <ToneMapping mode={composerMode} />
          {look.saturation !== 0 ? <HueSaturation saturation={look.saturation} /> : null}
        </EffectComposer>
      ) : null}
    </>
  );
}

interface ViewerBoundaryProps {
  model: ModelEntry;
  onError: () => void;
  children: ReactNode;
}

class ViewerBoundary extends Component<ViewerBoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: unknown) {
    console.error("3D viewer failed to start", error);
    this.props.onError();
  }

  render() {
    if (this.state.failed) return <ViewerError model={this.props.model} />;
    return this.props.children;
  }
}

function ViewerError({ model }: { model: ModelEntry }) {
  return (
    <div className="viewer-error" role="alert">
      <Link className="viewer-pill viewer-error__back" to="/" hash="collection">
        <ArrowLeft size={17} aria-hidden="true" />
        <span>All scenes</span>
      </Link>
      <div className="viewer-error__body">
        <p className="viewer-error__title">This scene could not start.</p>
        <p>
          The 3D viewer needs WebGL 2 and a working graphics context. Try a recent browser with
          hardware acceleration enabled, or download the model and open it in Blender.
        </p>
        <div className="viewer-error__actions">
          <a
            className="button-link button-link--light"
            href={model.assetUrl}
            download={`${model.slug}.glb`}
          >
            <Download size={17} aria-hidden="true" />
            Download the GLB
          </a>
          <Link className="button-link button-link--ghost" to="/" hash="collection">
            Back to the collection
          </Link>
        </div>
      </div>
    </div>
  );
}
