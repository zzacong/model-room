import type { ModelEntry } from "#/lib/catalog";
import { formatBytes } from "#/lib/format";

export function ViewerPlacard({ model }: { model: ModelEntry }) {
  return (
    <aside className="viewer-placard" aria-label={`About ${model.title}`}>
      <p className="viewer-placard__tags">{model.tags.join(", ")}</p>
      <h1>{model.title}</h1>
      <p className="viewer-placard__description">{model.description}</p>
      <p className="viewer-placard__meta">
        <span>{formatBytes(model.bytes)} GLB</span>
        <span>Live WebGL</span>
      </p>
    </aside>
  );
}
