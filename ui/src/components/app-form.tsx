import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, shortPath, type Detected, type Disk, type LocalApp, type Service } from "@/lib/api";
import { cn } from "@/lib/utils";

type Props = { app: LocalApp | null | undefined; apps: LocalApp[]; services: Service[]; categories: string[]; onClose: () => void; onSaved: () => void };

/** `app` : null pour un ajout, undefined quand le formulaire est fermé. */
export function AppForm({ app, onClose, ...rest }: Props) {
  return (
    <Dialog open={app !== undefined} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[calc(100dvh-32px)] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{app ? `Modifier ${app.name}` : "Ajouter une app"}</DialogTitle>
          <DialogDescription>Settinger lance la commande dans le dossier, comme dans ton terminal.</DialogDescription>
        </DialogHeader>
        {app !== undefined && <Fields app={app} onClose={onClose} {...rest} />}
      </DialogContent>
    </Dialog>
  );
}

function Fields({ app, apps, services, categories, onClose, onSaved }: Props) {
  const [f, setF] = useState({ cwd: app ? shortPath(app.cwd) : "", name: app?.name ?? "", cmd: app?.cmd ?? "", port: String(app?.port ?? ""), category: app?.category ?? "" });
  const [needs, setNeeds] = useState<string[]>(app?.needs ?? []);
  const [found, setFound] = useState<Detected | null>(null);
  const [folders, setFolders] = useState<string[]>([]);
  const [error, setError] = useState("");
  const typed = useRef({ name: !!app, cmd: !!app });  // ce que l'utilisateur a écrit n'est jamais remplacé
  const set = (k: keyof typeof f, v: string) => setF((x) => ({ ...x, [k]: v }));

  useEffect(() => {
    if (app) return;
    const known = new Set(apps.map((a) => a.cwd));
    api<Disk>("/api/disk").then((d) => setFolders(d.projects.map((p) => p.path).filter((p) => !known.has(p)).map(shortPath))).catch(() => { /* suggestions seulement */ });
  }, []); // eslint-disable-line

  useEffect(() => {
    let off = false;
    const t = window.setTimeout(async () => {
      if (!f.cwd.trim()) return setFound(null);
      const d = await api<Detected>(`/api/detect?path=${encodeURIComponent(f.cwd.trim())}`).catch(() => null);
      if (off || !d) return;
      setFound(d);
      const first = d.choices[0];
      setF((x) => ({
        ...x, name: typed.current.name ? x.name : d.name,
        ...(!typed.current.cmd && { cmd: first?.cmd ?? "", port: String(first?.port ?? "") }),
      }));
    }, 300);
    return () => { off = true; clearTimeout(t); };
  }, [f.cwd]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      await api("/api/app/save", { ...f, needs, id: app?.id });
      toast.success(`${f.name} enregistrée`);
      onClose();
      onSaved();
    } catch (x) { setError((x as Error).message); }
  }
  const choices = found?.choices ?? [];
  const options = [
    ...services.map((s) => ({ key: `service:${s.name.replace(".service", "")}`, label: s.name.replace(".service", ""), note: "service" })),
    ...apps.filter((a) => a.id !== app?.id).map((a) => ({ key: `app:${a.id}`, label: a.name, note: a.group })),
  ];
  return (
    <form onSubmit={submit} className="grid gap-4">
      <div className="grid gap-2">
        <Label htmlFor="f-cwd">Dossier</Label>
        <Input id="f-cwd" required list="folders" autoComplete="off" spellCheck={false} placeholder="~/Documents/GitHub/mon-projet" value={f.cwd} onChange={(e) => set("cwd", e.target.value)} />
        <datalist id="folders">{folders.map((x) => <option key={x} value={x} />)}</datalist>
        {!app && <p className="text-sm text-muted-foreground">{f.cwd && found && !found.exists ? "Ce dossier n'existe pas." : "Choisis un projet trouvé sur ton disque : le reste se remplit tout seul."}</p>}
      </div>
      <div className="grid gap-2">
        <Label htmlFor="f-name">Nom</Label>
        <Input id="f-name" required placeholder="Mon projet" value={f.name} onChange={(e) => { typed.current.name = true; set("name", e.target.value); }} />
      </div>
      <div className="grid gap-2">
        <Label htmlFor="f-cmd">Commande ou script</Label>
        <Input id="f-cmd" required spellCheck={false} placeholder="pnpm run dev, ./start.sh" value={f.cmd} onChange={(e) => { typed.current.cmd = true; set("cmd", e.target.value); }} />
        {choices.length > (app ? 0 : 1) && (
          <div role="group" aria-label="Commandes proposées" className="flex flex-wrap gap-1.5">
            {choices.map((c) => (
              <button key={c.cmd} type="button" aria-pressed={f.cmd === c.cmd} onClick={() => { typed.current.cmd = true; setF((x) => ({ ...x, cmd: c.cmd, port: String(c.port ?? "") })); }}
                className={cn("max-w-full truncate rounded-md border px-2 py-1 font-mono text-xs", f.cmd === c.cmd ? "border-primary/60 bg-plum" : "text-muted-foreground hover:text-foreground")}>{c.cmd}</button>
            ))}
          </div>
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-[120px_1fr]">
        <div className="grid content-start gap-2">
          <Label htmlFor="f-port">Port</Label>
          <Input id="f-port" type="number" min={1} max={65535} placeholder="Aucun" value={f.port} onChange={(e) => set("port", e.target.value)} />
        </div>
        <div className="grid content-start gap-2">
          <Label htmlFor="f-category">Catégorie</Label>
          <Input id="f-category" list="categories" maxLength={40} autoComplete="off" placeholder="Vide : d'après le dossier" value={f.category} onChange={(e) => set("category", e.target.value)} />
          <datalist id="categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
        </div>
      </div>
      {options.length > 0 && (
        <fieldset className="grid gap-2">
          <legend className="mb-2 text-sm font-medium">À démarrer avant</legend>
          <ul className="max-h-36 overflow-y-auto rounded-md border p-1">
            {options.map((o) => (
              <li key={o.key} className="flex items-center gap-2.5 rounded px-2 py-1.5 hover:bg-muted">
                <Checkbox id={`n-${o.key}`} checked={needs.includes(o.key)} onCheckedChange={(v) => setNeeds(v ? [...needs, o.key] : needs.filter((n) => n !== o.key))} />
                <Label htmlFor={`n-${o.key}`} className="flex-1 font-normal">{o.label}</Label>
                <span className="text-sm text-muted-foreground">{o.note}</span>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
      {error && <p role="alert" className="text-sm text-bad">{error}</p>}
      <DialogFooter>
        <Button type="button" variant="ghost" onClick={onClose}>Annuler</Button>
        <Button type="submit">Enregistrer</Button>
      </DialogFooter>
    </form>
  );
}
