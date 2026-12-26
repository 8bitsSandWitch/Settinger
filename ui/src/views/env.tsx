import { ClipboardCopy, FileKey, GitCompare, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, shortPath, usePoll, type EnvFile, type EnvProject, type EnvRow } from "@/lib/api";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";

const some = (n: number, one: string, many: string) => (n ? `${n} ${n > 1 ? many : one}` : null);
const problems = (f: EnvFile) => [some(f.missing, "manquante", "manquantes"), some(f.empty, "vide", "vides")].filter(Boolean).join(", ");
const toCheck = (p: EnvProject) => p.files.some((f) => f.missing || f.empty || f.tracked);

export function EnvView() {
  const { data: d, error } = usePoll<{ projects: EnvProject[] }>("/api/env", 10000);
  const [open, setOpen] = useState<{ p: EnvProject; a: string; b: string } | null>(null);
  if (!d) return <p className={error ? "text-bad" : "text-muted-foreground"}>{error ?? "Recherche des fichiers .env…"}</p>;
  const projects = [...d.projects].sort((a, b) => Number(toCheck(b)) - Number(toCheck(a)) || a.path.localeCompare(b.path));
  const n = projects.filter(toCheck).length;
  return (
    <>
      <PageTitle title="Fichiers .env">
        {n ? `${n} ${n > 1 ? "dossiers" : "dossier"} à vérifier sur ${projects.length}. ` : ""}Les valeurs ne sont jamais affichées : seulement le nom des variables et ce qui diffère.
      </PageTitle>
      {projects.length === 0 && <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">Aucun fichier .env dans les dossiers analysés. Tu peux les changer dans la page Packages.</p>}
      <ul className="grid gap-3">
        {projects.map((p) => {
          const real = p.files.filter((f) => !f.template), models = p.files.filter((f) => f.template);
          return (
            <li key={p.path} className="rounded-xl border bg-card">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 pt-3 pb-2">
                <div className="min-w-0 flex-1">
                  <h2 className="font-medium">{p.path.split("/").at(-1)}</h2>
                  <p className="text-sm wrap-anywhere text-muted-foreground">{shortPath(p.path)}</p>
                </div>
                {models.length > 0 && <p className="text-sm wrap-anywhere text-muted-foreground">{models.length > 1 ? "Modèles" : "Modèle"} : {models.map((m) => m.name).join(", ")}</p>}
              </div>
              {real.length === 0 && <p className="px-4 pb-3 text-sm text-gold">Pas encore de fichier .env. Copie le modèle, puis remplis-le.</p>}
              <ul className="divide-y border-t empty:hidden">
                {real.map((f) => {
                  const b = f.model ?? p.files.find((x) => x.name !== f.name)?.name;
                  return (
                    <li key={f.name} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2.5">
                      <FileKey className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                      <div className="min-w-44 flex-1">
                        <p className="font-mono text-sm">{f.name}</p>
                        <p className="text-sm text-muted-foreground">
                          {some(f.count, "variable", "variables") ?? "Aucune variable"}{f.model ? (problems(f) ? <span className="text-gold">, {problems(f)}</span> : <span className="text-ok">, complet</span>) : ", pas de modèle"}
                        </p>
                        {f.tracked && <p className="mt-0.5 flex items-start gap-1.5 text-sm text-gold"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />Suivi par git : ses valeurs partent avec tes commits.</p>}
                      </div>
                      {b && <Button size="sm" variant="outline" aria-label={`Comparer ${f.name} de ${p.path.split("/").at(-1)}`} onClick={() => setOpen({ p, a: f.name, b })}><GitCompare />Comparer</Button>}
                    </li>
                  );
                })}
              </ul>
            </li>
          );
        })}
      </ul>
      {open && <Compare key={`${open.p.path}/${open.a}`} {...open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Compare({ p, a: a0, b: b0, onClose }: { p: EnvProject; a: string; b: string; onClose: () => void }) {
  const [a, setA] = useState(a0), [b, setB] = useState(b0);
  const [all, setAll] = useState(false);
  const [rows, setRows] = useState<EnvRow[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let off = false;
    setRows(null); setError("");
    api<{ rows: EnvRow[] }>(`/api/env/compare?${new URLSearchParams({ path: p.path, a, b })}`).then((r) => { if (!off) setRows(r.rows); }).catch((e: Error) => { if (!off) setError(e.message); });
    return () => { off = true; };
  }, [p.path, a, b]);

  const model = p.files.find((f) => f.name === b)?.template;
  const text: Record<EnvRow["state"], [string, string]> = {
    missing: [`Absente de ${a}`, "text-gold"], empty: [`Vide dans ${a}`, "text-gold"], extra: [`Absente de ${b}`, "text-muted-foreground"],
    different: model ? ["Remplie", "text-ok"] : ["Valeurs différentes", "text-foreground"], same: model ? ["Même valeur que le modèle", "text-muted-foreground"] : ["Identique", "text-ok"],
  };
  const order = ["missing", "empty", "extra", "different", "same"];
  const differs = (r: EnvRow) => r.state !== "same" && !(model && r.state === "different");
  const shown = (rows ?? []).filter((r) => all || differs(r)).sort((x, y) => order.indexOf(x.state) - order.indexOf(y.state));
  const missing = (rows ?? []).filter((r) => r.state === "missing");
  const pick = (id: string, label: string, value: string, set: (v: string) => void) => (
    <div className="grid gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Select value={value} onValueChange={set}><SelectTrigger id={id} className="w-full font-mono"><SelectValue /></SelectTrigger>
        <SelectContent>{p.files.map((f) => <SelectItem key={f.name} value={f.name}>{f.name}</SelectItem>)}</SelectContent></Select>
    </div>
  );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-32px)] overflow-y-auto sm:max-w-xl">
        <DialogHeader><DialogTitle>Comparer dans {p.path.split("/").at(-1)}</DialogTitle><DialogDescription>Les valeurs restent masquées.</DialogDescription></DialogHeader>
        <div className="grid gap-4 sm:grid-cols-2">{pick("env-a", "Fichier", a, setA)}{pick("env-b", "Comparé à", b, setB)}</div>
        {error && <p role="alert" className="text-sm text-bad">{error}</p>}
        {rows && (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-[var(--primary)]" checked={all} onChange={(e) => setAll(e.target.checked)} />Voir toutes les variables ({rows.length})</label>
              {missing.length > 0 && <Button size="sm" variant="outline" onClick={() => navigator.clipboard.writeText(missing.map((r) => `${r.key}=\n`).join("")).then(() => toast.success(`À coller dans ${a}`), () => toast.error("Copie refusée par le navigateur."))}><ClipboardCopy />Copier les noms manquants</Button>}
            </div>
            {shown.length ? (
              <ul className="max-h-96 divide-y overflow-y-auto rounded-lg border" tabIndex={0} aria-label="Variables">
                {shown.map((r) => <li key={r.key} className="flex flex-wrap items-center justify-between gap-x-4 px-3 py-2 text-sm"><span className="font-mono wrap-anywhere">{r.key}</span><span className={cn("wrap-anywhere", text[r.state][1])}>{text[r.state][0]}</span></li>)}
              </ul>
            ) : <p className="rounded-lg border border-dashed p-6 text-center text-sm text-muted-foreground">{a === b ? "Choisis deux fichiers différents." : "Rien ne manque."}</p>}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
