import type { Source } from "../api/types";

// Groups the chunks of each document, so a file is listed once.
export function Sources({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return null;

  const groups = new Map<string, { name: string; items: Source[] }>();
  for (const source of sources) {
    const group = groups.get(source.document_id) ?? {
      name: source.source_filename,
      items: [],
    };
    group.items.push(source);
    groups.set(source.document_id, group);
  }

  return (
    <div className="sources">
      <div className="sources-title">Sources</div>
      <ul>
        {[...groups.entries()].map(([documentId, group]) => (
          <li key={documentId}>
            <span className="source-file">{group.name}</span>
            <span className="source-chunks">
              {group.items
                .map((item) =>
                  item.similarity_score === null
                    ? `chunk ${item.chunk_index}`
                    : `chunk ${item.chunk_index} (${item.similarity_score.toFixed(2)})`,
                )
                .join(", ")}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
