import { Link, createFileRoute } from "@tanstack/react-router";
import { ArrowDown, ArrowUpRight } from "lucide-react";
import type { CSSProperties } from "react";
import { RoomMark } from "#/components/RoomMark";
import { SiteFooter } from "#/components/SiteFooter";
import { models } from "#/generated/catalog";
import type { ModelEntry } from "#/lib/catalog";
import { formatBytes } from "#/lib/format";
import { absoluteUrl } from "#/lib/site";

const title = "Model Room — small worlds, built from scratch";
const description =
  "A working collection of 3D scenes: a dragon’s hoard, a table of mahjong tiles, a life-size illuminated Santa, a low-poly coffee break, a glowing desk lamp, a crimson pawn on a marble chessboard, a walnut bookshelf full of colour, a Geometry Nodes low-poly forest crossed by a winding dirt trail, a rustic stone windmill whose lattice sails turn in a four-second loop, a yellow rubber duck bobbing in a shallow refractive pool, a compact 60% mechanical keyboard in cream, graphite and orange, a pastel low-poly floating island whose pond spills over the rim as a waterfall into mist, and a vintage 35mm rangefinder camera in brushed silver and pebbled black leather with a ridged, blue-coated lens. Open any model and spin it around in your browser.";

export const Route = createFileRoute("/")({
  component: Home,
  head: () => {
    const shareImage = models[0] ? absoluteUrl(models[0].thumbnailUrl) : null;
    const shareUrl = absoluteUrl("/");
    return {
      meta: [
        { title },
        { name: "description", content: description },
        { property: "og:title", content: title },
        { property: "og:description", content: description },
        { property: "og:type", content: "website" },
        ...(shareImage ? [{ property: "og:image", content: shareImage }] : []),
        ...(shareUrl ? [{ property: "og:url", content: shareUrl }] : []),
      ],
      links: shareUrl ? [{ rel: "canonical", href: shareUrl }] : [],
    };
  },
});

function Home() {
  return (
    <div className="site" id="top">
      <a className="skip-link" href="#collection">
        Skip to the collection
      </a>

      <header className="site-header">
        <Link className="brand" to="/" aria-label="Model Room home">
          <RoomMark className="brand__mark" />
          <span>Model Room</span>
        </Link>
        <nav className="site-nav" aria-label="Primary">
          <a href="#collection">Collection</a>
          <span className="site-nav__count">{models.length} scenes</span>
        </nav>
      </header>

      <main id="main-content">
        <section className="hero" aria-labelledby="hero-title">
          <h1 className="hero__title" id="hero-title">
            <span className="hero__line">
              <span>Small worlds,</span>
            </span>
            <span className="hero__line">
              <span>built from scratch.</span>
            </span>
          </h1>
          <div className="hero__foot">
            <p className="hero__lede">
              A working collection of 3D scenes: a jewel-green dragon guarding its hoard, a mahjong
              table frozen mid-game, a life-size illuminated Santa photo-op, a low-poly ceramic mug
              resting on an oak coaster, a brushed-graphite task lamp glowing under its conical
              shade, a glossy red pawn holding a marble chessboard under studio lights, a warm
              walnut bookshelf lined with colourful books and a potted succulent, a Geometry Nodes
              low-poly forest where hundreds of pines and autumn trees frame a winding dirt trail, a
              rustic stone windmill with cream lattice sails turning in a four-second loop, a
              classic yellow rubber duck floating in a shallow refractive pool, a compact 60%
              mechanical keyboard whose cream and graphite keycaps gather around a single orange
              Escape key, a pastel low-poly floating island where a storybook cottage, three pines,
              a winding stepping-stone path and a pond-fed waterfall hover above faceted mist, and a
              vintage 35mm rangefinder camera in brushed silver and pebbled black leather with a
              ridged lens and a blue-coated convex front element. Every one starts as code and ends
              as something you can walk around.
            </p>
            <a className="jump-link" href="#collection">
              <span>Browse the rooms</span>
              <span className="jump-link__icon" aria-hidden="true">
                <ArrowDown size={18} />
              </span>
            </a>
          </div>
        </section>

        <section className="collection" id="collection" aria-labelledby="collection-title">
          <div className="collection__head">
            <h2 id="collection-title">The collection</h2>
            <p>Drag to orbit, scroll to zoom. Each scene opens in its own room.</p>
          </div>

          <div className="collection__grid">
            {models.map((model, index) => (
              <ModelCard key={model.slug} model={model} eager={index < 2} />
            ))}
          </div>
        </section>
      </main>

      <SiteFooter />
    </div>
  );
}

const CARD_DIMENSIONS: Record<ModelEntry["shape"], readonly [number, number]> = {
  wide: [1600, 1000],
  tall: [1200, 1500],
};

function ModelCard({ model, eager }: { model: ModelEntry; eager: boolean }) {
  const [width, height] = CARD_DIMENSIONS[model.shape];
  const style = { "--accent": model.accent } as CSSProperties;

  return (
    <article className={`model-card model-card--${model.shape}`} style={style}>
      <Link
        className="model-card__link"
        to="/models/$slug"
        params={{ slug: model.slug }}
        aria-label={`${model.title}: open the 3D viewer`}
      >
        <div className="model-card__frame">
          <img
            className="model-card__image"
            src={model.thumbnailUrl}
            alt=""
            width={width}
            height={height}
            loading={eager ? "eager" : "lazy"}
            fetchPriority={eager ? "high" : undefined}
            decoding="async"
          />
          <span className="model-card__open" aria-hidden="true">
            <span>Open scene</span>
            <ArrowUpRight size={17} />
          </span>
        </div>
        <div className="model-card__meta">
          <div className="model-card__text">
            <h3>
              <span className="model-card__dot" aria-hidden="true" />
              {model.title}
            </h3>
            <p>
              {model.tags.join(", ")}{" "}
              <span className="model-card__size">/ {formatBytes(model.bytes)}</span>
            </p>
          </div>
          <span className="model-card__arrow" aria-hidden="true">
            <ArrowUpRight size={20} />
          </span>
        </div>
      </Link>
    </article>
  );
}
