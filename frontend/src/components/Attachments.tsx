import { useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, downloadFile, qs } from "../lib/api";
import { fmtDateTime } from "../lib/format";
import { Card, useToast } from "./ui";

type Attachment = { id: number; filename: string; content_type: string; size: number; uploaded_at: string; sha256: string };

export function Attachments({ entityType, entityId, canWrite, locked = false }: {
  entityType: string; entityId: number; canWrite: boolean; locked?: boolean;
}) {
  const key = ["attachments", entityType, entityId];
  const { data = [] } = useQuery({ queryKey: key, queryFn: () => api.get<Attachment[]>(`/attachments${qs({ entity_type: entityType, entity_id: entityId })}`) });
  const queryClient = useQueryClient();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    try {
      for (const file of Array.from(files)) {
        await api.upload(`/attachments${qs({ entity_type: entityType, entity_id: entityId, filename: file.name })}`, file);
      }
      toast.success("Attached");
      queryClient.invalidateQueries({ queryKey: key });
    } catch (e) {
      toast.error(e);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <Card title={`Source documents (${data.length})`} actions={canWrite && <>
      <input ref={input} type="file" className="hidden" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.csv,.txt,.xlsx,.docx"
        onChange={(e) => upload(e.target.files)} />
      <button className="btn-secondary btn-sm" disabled={busy} onClick={() => input.current?.click()}>{busy ? "Uploading..." : "Attach file"}</button>
    </>}>
      {data.length === 0 ? <p className="text-sm text-slate-500">Attach the supplier's tax invoice, receipts or contracts.
        SARS requires source documents to be kept for at least five years.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">{data.map((a) => (
          <li key={a.id} className="flex items-center justify-between gap-2 py-1.5">
            <button className="link text-left" onClick={() => downloadFile(`/attachments/${a.id}/download`)}>{a.filename}</button>
            <span className="text-xs text-slate-500">{Math.ceil(a.size / 1024)} KB · {fmtDateTime(a.uploaded_at)}
              {canWrite && !locked && <button className="ml-2 text-red-700 hover:underline" onClick={async () => {
                if (!window.confirm(`Delete ${a.filename}?`)) return;
                try { await api.del(`/attachments/${a.id}`); queryClient.invalidateQueries({ queryKey: key }); } catch (e) { toast.error(e); }
              }}>delete</button>}
            </span>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}
