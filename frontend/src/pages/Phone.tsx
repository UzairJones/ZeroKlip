import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "../lib/auth";
import { fmtDateTime } from "../lib/format";
import { phone } from "../lib/phone";
import { Card, Modal, Notice, PageHeader, Spinner, useToast } from "../components/ui";

// Only in the Android app, where the books are on the phone and nowhere else.

type About = { version: string; backup: number | null; key: number | null };     // seconds since 1970

const useAbout = (enabled = true) => useQuery({ queryKey: ["phone"], enabled, queryFn: () => phone!.ask<About>("about") });
const when = (seconds: number) => fmtDateTime(new Date(seconds * 1000).toISOString());
const DAYS = 14;

export function PhonePage() {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { data: about } = useAbout();
  const [busy, setBusy] = useState("");
  const [licences, setLicences] = useState("");
  if (!about) return <Spinner />;

  async function save(what: "backup" | "key", done: string) {
    setBusy(what);
    try {
      if (await phone!.ask<boolean>(what)) { toast.success(done); await queryClient.invalidateQueries({ queryKey: ["phone"] }); }
    } catch (e) { toast.error(e); } finally { setBusy(""); }
  }
  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title="This phone" subtitle="Your books are on this phone and nowhere else." />
      <Card title="Back up your books">
        <div className="space-y-3 text-sm">
          <p>If this phone is lost or broken, or ZeroKlip is removed from it, only a backup can bring your books back. Android's own backup leaves them out, to keep them private.
            Make one every week and at every month-end, and keep a copy somewhere else, such as on your computer.</p>
          <Notice kind={about.backup ? "info" : "warning"}>{about.backup ? <>Last backup: {when(about.backup)}</> : "There is no backup yet."}</Notice>
          <button type="button" className="btn-primary" disabled={!!busy} onClick={() => save("backup", "Backup saved")}>{busy === "backup" ? "Backing up..." : "Back up now"}</button>
        </div>
      </Card>
      <Card title="Encryption key">
        <div className="space-y-3 text-sm">
          <p>ID, tax and bank numbers are encrypted, and a backup is no use without this key. It is never in a backup. Save it once, in another place than your backups, because
            whoever has both can read everything.</p>
          <Notice kind={about.key ? "info" : "warning"}>{about.key ? <>Key saved: {when(about.key)}</> : "The key was not saved from this phone yet."}</Notice>
          <button type="button" className={about.key ? "btn-secondary" : "btn-primary"} disabled={!!busy} onClick={() => save("key", "Key saved")}>Save the key</button>
        </div>
      </Card>
      <Card title="Another phone or computer">
        <p className="text-sm">Books don't keep each other up to date. To go on somewhere else, take a backup and the key there: <Link className="link" to="/guides/admin--android">how to move your books</Link>.</p>
      </Card>
      <Card title="About ZeroKlip">
        <div className="space-y-3 text-sm">
          <p>Version {about.version}. Free and open source, under the Apache License 2.0.</p>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-secondary" onClick={() => phone!.ask("source")}>Source and updates</button>
            <button type="button" className="btn-secondary" onClick={async () => setLicences(await phone!.ask<string>("notice"))}>Licences</button>
          </div>
        </div>
      </Card>
      <Modal title="Licences" open={!!licences} onClose={() => setLicences("")} wide><pre className="whitespace-pre-wrap break-words text-xs">{licences}</pre></Modal>
    </div>
  );
}

/** On the dashboard, when the last backup is too long ago. */
export function BackupReminder() {
  const { can } = useAuth();
  const wanted = !!phone && can("users:manage");
  const { data: about } = useAbout(wanted);
  if (!wanted || !about || (about.backup && Date.now() / 1000 - about.backup < DAYS * 86400)) return null;
  return (
    <Notice kind="warning">{about.backup ? <>Your last backup was made on {when(about.backup)}.</> : "Your books are only on this phone, and there is no backup yet."} <Link className="link font-medium" to="/phone">Back up</Link></Notice>
  );
}
