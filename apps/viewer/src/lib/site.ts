const configured = import.meta.env.VITE_SITE_URL?.trim();

export const siteUrl = configured ? configured.replace(/\/+$/, "") : null;

export function absoluteUrl(path: string): string | null {
  return siteUrl ? new URL(path, `${siteUrl}/`).href : null;
}
