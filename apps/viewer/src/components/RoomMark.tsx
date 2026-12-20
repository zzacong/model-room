export function RoomMark({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M12 2.6 21 7.5v9L12 21.4 3 16.5v-9L12 2.6Z" />
      <path d="M3 7.5 12 12.3l9-4.8M12 12.3v9.1" />
    </svg>
  );
}
