import { ArrowLeft, ChevronRight, Download, FolderCog, LoaderCircle, Plus, RotateCw, Trash2, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { AddPackage } from "@/components/add-package";
import { useConfirm } from "@/components/confirm";
import { JobCard, useJobEnd } from "@/components/job";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { ago, api, bytes, KINDS, shortPath, usePoll, type Disk, type DiskProject, type Kind, type Project, type Section } from "@/lib/api";
import { useSaved } from "@/lib/use-saved";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";
import { UvGroupsView } from "./uv-groups";

const fail = (e: Error) => toast.error(e.message);
const link = (path: string) => `#packages/${encodeURIComponent(path)}`;

export function PackagesView({ path }: { path: string | null }) {
  return path ? <ProjectView key={path} path={path} /> : <Overview />;
}

function Chips<T extends string>({ label, items, value, set }: { label: string; items: readonly (readonly [T, string])[]; value: T; set: (v: T) => void }) {
  return (
    <div role="group" aria-label={label} className="flex rounded-lg bg-muted p-1 text-sm">
      {items.map(([id, text]) => (
        <button key={id} type="button" aria-pressed={value === id} onClick={() => set(id)}
          className={cn("rounded-md px-3 py-1", value === id ? "bg-card font-medium shadow-sm" : "text-muted-foreground hover:text-foreground")}>{text}</button>
      ))}
    </div>
  );
}

function Overview() {
  const { data: d, error, refresh } = usePoll<Disk>("/api/disk", 1500);
  const [kind, setKind] = useState<Kind | "all">("all");
  const [sort, setSort] = useSaved("disk-sort", ["size", "old"]);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [folders, setFolders] = useState(false);
  const confirm = useConfirm();
  useJobEnd(d?.job);
  if (!d) return <p className="text-muted-foreground">{error ?? "Lecture des projets…"}</p>;

  const send = (body: object) => api("/api/disk", body).then(refresh);
  const heavy = d.projects.filter((p) => p.size > 0);
  const shown = heavy.filter((p) => kind === "all" || p.kinds.includes(kind)).sort((a, b) => sort === "size" ? b.size - a.size : a.modified - b.modified);
  const light = d.projects.filter((p) => p.size === 0 && (kind === "all" || p.kinds.includes(kind)));
  const total = heavy.reduce((s, p) => s + p.size, 0), max = Math.max(1, ...heavy.map((p) => p.size));
  const chosen = heavy.filter((p) => picked.has(p.path)), freed = chosen.reduce((s, p) => s + p.free, 0);
  const busy = d.job.running || d.scanning;

  return (
    <>
      <PageTitle title="Packages" action={
        <div className="flex gap-2">
          <Button variant="outline" onClick={() => setFolders(true)}><FolderCog />Dossiers</Button>
          <Button variant="outline" disabled={busy} onClick={() => send({ action: "scan" }).catch(fail)}><RotateCw className={cn(d.scanning && "animate-spin")} />Analyser</Button>
        </div>
      }>
        {heavy.length
          ? `Les dépendances de ${heavy.length} projets pèsent ${bytes(total)}. Il reste ${bytes(d.free)} sur le disque.`
          : d.scanning ? "Recherche des projets et calcul de leur poids…" : `Aucune dépendance installée dans ${d.roots.join(", ")}.`}
      </PageTitle>
      <JobCard job={d.job} />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Chips label="Type de projet" value={kind} set={setKind} items={[["all", "Tous"], ...(Object.entries(KINDS) as [Kind, string][])]} />
        <Chips label="Trier" value={sort} set={setSort} items={[["size", "Plus lourds"], ["old", "Plus anciens"]]} />
        {d.scanning && heavy.length > 0 && <span role="status" className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin" aria-hidden />Analyse en cours</span>}
      </div>

      {shown.length > 0 ? (
        <ul className="divide-y overflow-hidden rounded-xl border bg-card">
          {shown.map((p) => <ProjectRow key={p.path} p={p} max={max} checked={picked.has(p.path)} disabled={busy}
            check={(v) => { const s = new Set(picked); if (v) s.add(p.path); else s.delete(p.path); setPicked(s); }} />)}
        </ul>
      ) : <p className="rounded-xl border border-dashed p-8 text-center text-muted-foreground">{d.scanning ? "Analyse en cours…" : "Aucun projet avec des dépendances installées."}</p>}

      {light.length > 0 && (
        <details className="mt-4">
          <summary className="cursor-pointer text-sm text-muted-foreground hover:text-foreground">{light.length} {light.length > 1 ? "projets" : "projet"} sans dépendances installées</summary>
          <ul className="mt-2 divide-y rounded-xl border bg-card">
            {light.map((p) => <li key={p.path}><a href={link(p.path)} className="flex items-center gap-3 p-3 hover:bg-muted/60"><Names p={p} /><ChevronRight className="size-4 text-muted-foreground" aria-hidden /></a></li>)}
          </ul>
        </details>
      )}

      {d.caches.length > 0 && (
        <section className="mt-8">
          <h2 className="font-medium">Caches de téléchargement</h2>
          <p className="mb-3 text-sm text-muted-foreground">Partagés entre tous les projets. Les vider ne casse rien : la prochaine installation téléchargera de nouveau.</p>
          <ul className="divide-y rounded-xl border bg-card">
            {[...d.caches].sort((a, b) => b.size - a.size).map((c) => (
              <li key={c.id} className="flex items-center gap-3 p-3">
                <div className="min-w-0 flex-1"><p className="font-medium">{c.name}</p><p className="truncate text-sm text-muted-foreground">{shortPath(c.path)}{!c.clean && ". Utilisé directement par tes projets"}</p></div>
                <span className="text-sm tabular-nums">{bytes(c.size)}</span>
                {c.clean && <Button size="sm" variant="outline" disabled={busy || c.size === 0} aria-label={`Vider le cache ${c.name}`} onClick={() => confirm({
                  title: `Vider le cache ${c.name} ?`, action: "Vider", text: `Jusqu'à ${bytes(c.size)} libérés dans ${shortPath(c.path)}. Tes projets continuent de marcher.`,
                  run: () => { send({ action: "cache", id: c.id }).catch(fail); window.scrollTo({ top: 0 }); },
                })}><Trash2 />Vider</Button>}
              </li>
            ))}
          </ul>
        </section>
      )}

      {chosen.length > 0 && !busy && (
        <div role="status" className="scene sticky bottom-20 z-20 mt-4 flex flex-wrap items-center gap-3 rounded-xl p-4 text-white shadow-lg md:bottom-4">
          <p className="min-w-48 flex-1">{chosen.length > 1 ? `${chosen.length} projets choisis` : chosen[0].name} : environ {bytes(freed)} à libérer</p>
          <Button variant="ghost" className="text-white hover:bg-white/15 hover:text-white dark:hover:bg-white/15" onClick={() => setPicked(new Set())}>Annuler</Button>
          <Button onClick={() => askClean(chosen, () => { send({ action: "clean", paths: chosen.flatMap((p) => p.artifacts.map((a) => a.path)) }).then(() => setPicked(new Set())).catch(fail); window.scrollTo({ top: 0 }); })}><Trash2 />Supprimer les dépendances</Button>
        </div>
      )}
      <Folders key={d.roots.join()} open={folders} onClose={() => setFolders(false)} roots={d.roots} save={(roots) => send({ action: "roots", roots })} />
    </>
  );

  function askClean(ps: DiskProject[], run: () => void) { confirm(cleanText(ps, run)); }
}

const cleanText = (ps: DiskProject[] | Project[], run: () => void) => ({
  title: ps.length > 1 ? `Supprimer les dépendances de ${ps.length} projets ?` : `Supprimer les dépendances de ${ps[0].name} ?`, action: "Supprimer", run,
  text: `Seront supprimés : ${ps.flatMap((p) => p.artifacts.map((a) => shortPath(a.path))).join(", ")}. Ton code n'est pas touché. Il faudra les réinstaller avant de relancer.`,
});

function Names({ p }: { p: DiskProject }) {
  return (
    <div className="min-w-0 flex-1">
      <p className="font-medium break-words">{p.name}</p>
      <p className="truncate text-sm text-muted-foreground">{p.kinds.map((k) => KINDS[k]).join(", ")}, {shortPath(p.path)}</p>
    </div>
  );
}

function ProjectRow({ p, max, checked, disabled, check }: { p: DiskProject; max: number; checked: boolean; disabled: boolean; check: (v: boolean) => void }) {
  return (
    <li className={cn("relative flex items-center gap-4 p-3 transition-colors hover:bg-muted/60", checked && "bg-plum/40 dark:bg-plum/50")}>
      <Checkbox className="relative z-10 size-5" checked={checked} disabled={disabled} onCheckedChange={(v) => check(!!v)} aria-label={`Choisir ${p.name} pour le nettoyage`} />
      <a href={link(p.path)} className="min-w-0 flex-1 after:absolute after:inset-0"><Names p={p} /></a>
      <span className="text-sm text-muted-foreground max-md:hidden">{ago(p.modified)}</span>
      <span className="w-24 shrink-0 text-right text-sm tabular-nums">
        {bytes(p.size)}
        <span aria-hidden className="mt-1.5 flex h-1 justify-end rounded-full bg-muted"><span className="rounded-full bg-primary" style={{ width: `${(p.size / max) * 100}%` }} /></span>
      </span>
      <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
    </li>
  );
}

function Folders({ open, onClose, roots, save }: { open: boolean; onClose: () => void; roots: string[]; save: (r: string[]) => Promise<unknown> }) {
  const [text, setText] = useState(roots.join("\n"));
  const [error, setError] = useState("");
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Dossiers analysés</DialogTitle>
          <DialogDescription>Settinger y cherche les projets npm, Python et Flutter, sous-dossiers compris. Un dossier par ligne.</DialogDescription>
        </DialogHeader>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); save(text.split("\n")).then(() => { setError(""); onClose(); }).catch((x: Error) => setError(x.message)); }}>
          <div className="grid gap-2">
            <Label htmlFor="roots">Dossiers</Label>
            <textarea id="roots" rows={4} spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} className="rounded-md border bg-transparent px-3 py-2 font-mono text-sm outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50" />
          </div>
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
          <DialogFooter><Button type="button" variant="ghost" onClick={onClose}>Annuler</Button><Button type="submit">Enregistrer</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function ProjectView({ path }: { path: string }) {
  const { data: p, error, refresh } = usePoll<Project>(`/api/project?path=${encodeURIComponent(path)}`, 2000);
  const confirm = useConfirm();
  useJobEnd(p?.job);
  const back = <a href="#packages" className="mb-3 inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4" aria-hidden />Tous les projets</a>;
  if (!p) return <>{back}<p className={error ? "text-bad" : "text-muted-foreground"}>{error ?? "Pesée des packages…"}</p></>;
  const total = p.artifacts.reduce((s, a) => s + a.size, 0);
  const send = async (body: object) => { await api("/api/project", { path, ...body }); await refresh(); window.scrollTo({ top: 0 }); };
  return (
    <>
      {back}
      <PageTitle title={p.name} action={total > 0 && (
        <Button variant="outline" disabled={p.job.running} onClick={() => confirm(cleanText([p], () => { api("/api/disk", { action: "clean", paths: p.artifacts.map((a) => a.path) }).then(refresh).catch(fail); }))}><Trash2 />Supprimer les dépendances</Button>
      )}>
        {shortPath(p.path)}. {total ? p.artifacts.map((a) => `${a.what} (${a.path.slice(p.path.length + 1)}) : ${bytes(a.size)}`).join(", ") : "Aucune dépendance installée"}. Il reste {bytes(p.free)} sur le disque.
      </PageTitle>
      <JobCard job={p.job} />
      {p.sections.map((s) => s.kind === "python" && p.groups
        ? <UvGroupsView key={s.kind} path={path} />
        : <Packs key={s.kind} s={s} total={total} running={p.job.running} send={send} />)}
    </>
  );
}

const EXAMPLES: Record<Kind, string> = { node: "zod, ou zod@4", python: "plotly, ou plotly>=6", flutter: "http, ou http:^1.2.0" };

function Packs({ s, total, running, send }: { s: Section; total: number; running: boolean; send: (body: object) => Promise<void> }) {
  const [adding, setAdding] = useState(false);
  const confirm = useConfirm();
  const direct = s.packages.filter((x) => x.direct), other = s.packages.filter((x) => !x.direct);
  const max = Math.max(1, ...s.packages.map((x) => x.size)), off = running || !s.available;
  const known = s.packages.reduce((n, x) => n + x.size, 0);
  const rows = (items: typeof direct) => (
    <ul className="divide-y rounded-xl border bg-card">
      {items.map((x) => (
        <li key={x.name} className="flex items-center gap-3 px-3 py-2">
          <p className="min-w-0 flex-1 break-words">{x.name} <span className="text-sm text-muted-foreground">{x.version ?? "non installé"}{x.dev && ", développement"}</span></p>
          <span className="w-24 shrink-0 text-right text-sm tabular-nums">
            {x.size ? bytes(x.size) : "–"}
            <span aria-hidden className="mt-1 flex h-1 justify-end rounded-full bg-muted"><span className="rounded-full bg-primary" style={{ width: `${(x.size / max) * 100}%` }} /></span>
          </span>
          {x.direct || s.kind === "python" ? (
            <Button size="icon-sm" variant="ghost" disabled={off} aria-label={`Retirer ${x.name}`} title={`Retirer ${x.name}`} onClick={() => confirm({
              title: `Retirer ${x.name} ?`, action: "Retirer", run: () => { send({ kind: s.kind, action: "remove", name: x.name }).catch(fail); },
              text: x.direct ? "Il sera désinstallé. Le code qui l'utilise ne marchera plus." : "Un autre package en a peut-être besoin. Le code qui l'utilise ne marchera plus.",
            })}><X /></Button>
          ) : <span className="w-8" />}
        </li>
      ))}
    </ul>
  );
  return (
    <section className="mb-8">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="flex-1 font-medium">{KINDS[s.kind]} <span className="font-normal text-muted-foreground">avec {s.tool}</span></h2>
        <Button variant="outline" disabled={off} onClick={() => send({ kind: s.kind, action: "install" }).catch(fail)}><Download />Tout installer</Button>
        <Button disabled={off} onClick={() => setAdding(true)}><Plus />Ajouter un package</Button>
      </div>
      {!s.available && <p className="mb-3 rounded-lg border border-gold p-3 text-sm text-gold">{s.tool} est introuvable dans un nouveau terminal : tu peux voir le poids, mais pas ajouter ni retirer.{["pnpm", "yarn", "bun"].includes(s.tool) && <> Pour l'installer : <code className="font-mono">npm install -g {s.tool}</code></>}</p>}
      {s.tool === "pip" && <p className="mb-3 text-sm text-muted-foreground">pip n'écrit pas dans requirements.txt : pense à le mettre à jour après un ajout ou un retrait.</p>}
      {s.kind === "flutter" && <p className="mb-3 text-sm text-muted-foreground">Ces packages sont rangés dans un cache commun à tous tes projets Flutter.</p>}
      {direct.length > 0 ? rows(direct) : <p className="text-muted-foreground">Aucun package déclaré.</p>}
      {other.length > 0 && <details className="mt-3"><summary className="cursor-pointer text-sm text-muted-foreground hover:text-foreground">{other.length > 1 ? `${other.length} packages installés` : "1 package installé"} pour les précédents, {bytes(other.reduce((n, x) => n + x.size, 0))}</summary><div className="mt-2">{rows(other)}</div></details>}
      {s.kind === "node" && total > known && known > 0 && <p className="mt-3 text-sm text-muted-foreground">Le reste du poids vient des packages dont ceux-ci ont besoin et des fichiers compilés.</p>}
      <AddPackage open={adding} onClose={() => setAdding(false)} example={EXAMPLES[s.kind]}
        targets={s.kind === "python" ? [] : [["", "Utilisé par l'app"], ["dev", "Développement seulement"]].map(([v, l]) => [v || "app", l] as [string, string])}
        add={(name, target) => send({ kind: s.kind, action: "add", name, dev: target === "dev" })} />
    </section>
  );
}
