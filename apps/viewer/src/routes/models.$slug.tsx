import { createFileRoute, notFound } from "@tanstack/react-router";
import { ViewerStage } from "#/components/ViewerStage";
import { modelsBySlug } from "#/generated/catalog";
import { shareMeta } from "#/lib/site";

export const Route = createFileRoute("/models/$slug")({
  loader: ({ params }) => {
    const model = modelsBySlug.get(params.slug);
    if (!model) throw notFound();
    return model;
  },
  head: ({ loaderData }) => {
    if (!loaderData) return { meta: [{ title: "Scene not found — Model Room" }] };
    const { title, description, slug, shape } = loaderData;
    const pageTitle = `${title} — Model Room`;
    const imageAlt = `${title} — ${shape === "tall" ? "portrait" : "wide"} 3D scene in Model Room`;
    const share = shareMeta({
      title: pageTitle,
      description,
      path: `/models/${slug}`,
      imagePath: loaderData.ogImageUrl,
      imageAlt,
    });
    return {
      meta: [
        { title: pageTitle },
        { name: "description", content: description },
        ...share.meta,
        { name: "theme-color", content: "#121317" },
      ],
      links: share.links,
    };
  },
  component: ModelPage,
});

function ModelPage() {
  const model = Route.useLoaderData();
  return <ViewerStage key={model.slug} model={model} />;
}
