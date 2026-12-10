/** Footer with the map-tile attribution text from `/api/config`. */
export default function AttributionFooter({ attribution }: { attribution: string | null }) {
  return (
    <footer className="attribution">
      <small>{attribution ?? ""}</small>
    </footer>
  );
}
