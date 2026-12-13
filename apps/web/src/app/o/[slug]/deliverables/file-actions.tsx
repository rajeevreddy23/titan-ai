"use client";

import { useState, useTransition } from "react";
import { Download, Eye, Pencil, Trash2 } from "lucide-react";
import type { FileInfo } from "@/lib/titan";
import { deleteFile, renameFile } from "../workforce-actions";

const PREVIEWABLE = /^(image\/(png|jpeg|gif|webp)|application\/pdf|text\/plain|text\/csv|text\/markdown)$/;

export function FileRowActions({ slug, file, canEdit }: { slug: string; file: FileInfo; canEdit: boolean }) {
  const [pending, start] = useTransition();
  const [error, setError] = useState<string | null>(null);
  const url = `/api/titan/organizations/${slug}/files/${file.id}/download`;
  const button = "rounded-md p-1.5 text-muted transition-colors hover:bg-surface-3 hover:text-fg disabled:opacity-50";
  return (
    <div className="flex items-center gap-1">
      {error ? <span className="mr-2 text-[12px] text-danger">{error}</span> : null}
      {PREVIEWABLE.test(file.mime_type) ? (
        <a href={`${url}?inline=true`} target="_blank" rel="noopener" className={button} aria-label={`Preview ${file.name}`}>
          <Eye className="size-4" />
        </a>
      ) : null}
      <a href={url} className={button} aria-label={`Download ${file.name}`}>
        <Download className="size-4" />
      </a>
      {canEdit ? (
        <>
          <button
            className={button}
            disabled={pending}
            aria-label={`Rename ${file.name}`}
            onClick={() => {
              const name = prompt("New file name", file.name)?.trim();
              if (!name || name === file.name) return;
              start(async () => {
                const r = await renameFile(slug, file.id, name);
                setError(r.ok ? null : r.error);
              });
            }}
          >
            <Pencil className="size-4" />
          </button>
          <button
            className={button}
            disabled={pending}
            aria-label={`Delete ${file.name}`}
            onClick={() => {
              if (!confirm(`Delete ${file.name}? This cannot be undone.`)) return;
              start(async () => {
                const r = await deleteFile(slug, file.id);
                setError(r.ok ? null : r.error);
              });
            }}
          >
            <Trash2 className="size-4" />
          </button>
        </>
      ) : null}
    </div>
  );
}
