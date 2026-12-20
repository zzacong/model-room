import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import type { ModelEntry } from "#/lib/catalog";
import { ViewerLoading } from "./ViewerLoading";

const ModelViewer = lazy(() => import("./ModelViewer"));

export function ViewerStage({ model }: { model: ModelEntry }) {
  const [mounted, setMounted] = useState(false);
  const handleReady = useCallback(() => undefined, []);

  useEffect(() => {
    setMounted(true);
  }, []);

  if (!mounted) return <ViewerLoading model={model} />;

  return (
    <Suspense fallback={<ViewerLoading model={model} />}>
      <ModelViewer model={model} onReady={handleReady} />
    </Suspense>
  );
}
