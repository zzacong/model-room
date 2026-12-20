import { Link } from "@tanstack/react-router";
import { ArrowLeft, Download } from "lucide-react";
import type { ModelEntry } from "#/lib/catalog";
import { formatBytes } from "#/lib/format";
import { ViewerPlacard } from "./ViewerPlacard";

export function ViewerLoading({ model }: { model: ModelEntry }) {
  return (
    <main className="viewer-page viewer-page--loading" aria-busy="true">
      <div className="viewer-stage-bg" aria-hidden="true" />
      <header className="viewer-top">
        <Link className="viewer-pill viewer-back" to="/" hash="collection">
          <ArrowLeft size={17} aria-hidden="true" />
          <span>All scenes</span>
        </Link>
        <div className="viewer-top__actions">
          <a className="viewer-pill" href={model.assetUrl} download={`${model.slug}.glb`}>
            <Download size={16} aria-hidden="true" />
            <span>GLB</span>
            <span className="viewer-pill__size">{formatBytes(model.bytes)}</span>
          </a>
        </div>
      </header>
      <ViewerPlacard model={model} />
      <div className="viewer-loader">
        <div
          className="viewer-loader__backdrop"
          style={{ backgroundImage: `url(${model.thumbnailUrl})` }}
        />
        <div className="viewer-loader__content" role="status" aria-live="polite">
          <p className="viewer-loader__title">{model.title}</p>
          <div className="viewer-loader__progress">
            <span>Opening the room…</span>
          </div>
          <div className="viewer-loader__track" />
        </div>
      </div>
    </main>
  );
}
