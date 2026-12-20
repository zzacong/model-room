import { createFileRoute, notFound } from "@tanstack/react-router";
import { ViewerStage } from "#/components/ViewerStage";
import { modelsBySlug } from "#/generated/catalog";
import { absoluteUrl } from "#/lib/site";

export const Route = createFileRoute("/models/$slug")({
  loader: ({ params }) => {
    const model = modelsBySlug.get(params.slug);
    if (!model) throw notFound();
    return model;
  },
  head: ({ loaderData }) => {
    if (!loaderData) return { meta: [{ title: "Scene not found — Model Room" }] };
    const { title, description, thumbnailUrl } = loaderData;
    const pageTitle = `${title} — Model Room`;
    const shareImage = absoluteUrl(thumbnailUrl);
    const shareUrl = absoluteUrl(`/models/${loaderData.slug}`);
    return {
      meta: [
        { title: pageTitle },
        { name: "description", content: description },
        { property: "og:title", content: pageTitle },
        { property: "og:description", content: description },
        { property: "og:type", content: "website" },
        ...(shareImage ? [{ property: "og:image", content: shareImage }] : []),
        ...(shareUrl ? [{ property: "og:url", content: shareUrl }] : []),
        { name: "theme-color", content: "#121317" },
      ],
      links: shareUrl ? [{ rel: "canonical", href: shareUrl }] : [],
    };
  },
  component: ModelPage,
});

function ModelPage() {
  const model = Route.useLoaderData();
  return <ViewerStage key={model.slug} model={model} />;
}
