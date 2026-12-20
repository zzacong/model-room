import { Link } from "@tanstack/react-router";
import { ArrowLeft } from "lucide-react";
import { RoomMark } from "./RoomMark";

export function NotFoundPage() {
  return (
    <main className="not-found" id="main-content">
      <Link className="not-found__brand" to="/">
        <RoomMark />
        <span>Model Room</span>
      </Link>
      <div className="not-found__body">
        <p className="not-found__code">404</p>
        <h1>This room is empty.</h1>
        <p>
          The address does not match a scene in the collection. It may have been moved, or it may
          never have been built.
        </p>
        <Link className="button-link" to="/" hash="collection">
          <ArrowLeft size={17} aria-hidden="true" />
          Back to the collection
        </Link>
      </div>
    </main>
  );
}
