import { defineConfig } from "vite";
import { tanstackStart } from "@tanstack/react-start/plugin/vite";
import viteReact from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { models } from "./src/generated/catalog.ts";

// List pages explicitly instead of crawling links: the crawler follows GLB
// download links and rewrites the binary assets as HTML.
const prerenderPages = [
  { path: "/", prerender: { enabled: true } },
  ...models.map((model) => ({
    path: `/models/${model.slug}`,
    prerender: { enabled: true },
  })),
];

const allowedHosts = ["macbookm5.quoll-draco.ts.net"];

export default defineConfig({
  resolve: { tsconfigPaths: true },
  server: { allowedHosts },
  preview: { allowedHosts },
  plugins: [
    tailwindcss(),
    tanstackStart({
      pages: prerenderPages,
      prerender: {
        enabled: true,
        crawlLinks: false,
        autoStaticPathsDiscovery: false,
        failOnError: true,
      },
    }),
    viteReact(),
  ],
});
