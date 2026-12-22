const configured = import.meta.env.VITE_SITE_URL?.trim();

export const siteUrl = configured ? configured.replace(/\/+$/, "") : null;

export function absoluteUrl(path: string): string | null {
  return siteUrl ? new URL(path, `${siteUrl}/`).href : null;
}

interface ShareMetaInput {
  title: string;
  description: string;
  path: string;
  imagePath: string;
  imageAlt: string;
}

export function shareMeta({ title, description, path, imagePath, imageAlt }: ShareMetaInput) {
  const shareUrl = absoluteUrl(path);
  const shareImage = absoluteUrl(imagePath);
  return {
    meta: [
      { property: "og:site_name", content: "Model Room" },
      { property: "og:title", content: title },
      { property: "og:description", content: description },
      { property: "og:type", content: "website" },
      ...(shareUrl ? [{ property: "og:url", content: shareUrl }] : []),
      ...(shareImage
        ? [
            { property: "og:image", content: shareImage },
            { property: "og:image:type", content: "image/jpeg" },
            { property: "og:image:width", content: "1200" },
            { property: "og:image:height", content: "630" },
            { property: "og:image:alt", content: imageAlt },
            { name: "twitter:image", content: shareImage },
            { name: "twitter:image:alt", content: imageAlt },
          ]
        : []),
      { name: "twitter:card", content: "summary_large_image" },
      { name: "twitter:title", content: title },
      { name: "twitter:description", content: description },
    ],
    links: shareUrl ? [{ rel: "canonical", href: shareUrl }] : [],
  };
}
