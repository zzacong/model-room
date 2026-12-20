import { models } from "#/generated/catalog";
import { formatCount } from "#/lib/format";
import { RoomMark } from "./RoomMark";

export function SiteFooter() {
  const tidePublished = models.some((model) => model.slug === "tide-and-palms");

  return (
    <footer className="site-footer">
      <a className="site-footer__top" href="#top" aria-label="Back to the top">
        <span>Back to the top</span>
        <span className="site-footer__arrow" aria-hidden="true">
          ↑
        </span>
      </a>
      <div className="site-footer__manifesto">
        <p>Made one mesh at a time.</p>
      </div>
      <div className="site-footer__colophon">
        <a className="site-footer__brand" href="#top">
          <RoomMark />
          <span>Model Room</span>
        </a>
        <p>
          {formatCount(models.length, "scene")} from a growing 3D sketchbook. Each one is built
          procedurally in Blender and shown live in the browser from a single glTF file.
        </p>
        <p className="site-footer__bench">
          {tidePublished
            ? "More studies are on the bench."
            : "On the bench: Tide & Palms, a hidden beach bar still waiting for its web export."}
        </p>
      </div>
    </footer>
  );
}
