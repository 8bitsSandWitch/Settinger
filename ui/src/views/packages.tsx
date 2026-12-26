import { LoaderCircle, Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { useConfirm } from "@/components/confirm";
import { Log } from "@/components/log";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { api, bytes, shortPath, usePoll, type Group, type Pack, type Packages } from "@/lib/api";
import { cn } from "@/lib/utils";
import { PageTitle } from "./system";

const ABOUT: Record<string, string> = {
  torch: "Réseaux de neurones avec PyTorch", nlp: "Traitement du texte classique", transformers: "Modèles Hugging Face",
  image: "Traitement d'image", multimedia: "Audio et vidéo", bigdata: "Gros volumes de données",
};

/** Ajoute les groupes inclus par ceux qui sont choisis. */
function closure(chosen: Set<string>, groups: Group[]) {
  const all = new Set(chosen);
  for (let n = -1; n !== all.size; ) {
    n = all.size;
    for (const g of groups) if (all.has(g.name)) g.includes.forEach((i) => all.add(i));
  }
  return all;
}

export function PackagesView() {
  const [fast, setFast] = useState(false);
  const { data: p, error, refresh } = usePoll<Packages>("/api/packages", fast ? 1000 : 4000);
  const last = useRef<Packages | null>(null);
  if (p) last.current = p;
  const d = p ?? last.current;
  const [choice, setChoice] = useState<Set<string> | null>(null);
  const [name, setName] = useState("");
  const [target, setTarget] = useState("socle");
  const confirm = useConfirm();
  const running = d?.job.running ?? false;
  const was = useRef(false);

  useEffect(() => {
    if (!d) return;
    if (was.current && !running) {
      setChoice(null);
      if (d.job.ok) toast.success("Packages à jour"); else toast.error("L'installation a échoué. Détails dans le journal.");
    }
    was.current = running;
    setFast(running);
  }, [running, d]);

  if (!d) return <p className="text-muted-foreground">{error ?? "Lecture des packages…"}</p>;

  const before = new Set(d.groups.filter((g) => g.installed).map((g) => g.name));
  const chosen = choice ?? before, wanted = closure(chosen, d.groups);
  const plus = [...wanted].filter((x) => !before.has(x)), minus = [...before].filter((x) => !wanted.has(x));
  const changed = plus.length + minus.length > 0;

  async function job(body: object) {
    try { await api("/api/packages", body); was.current = true; await refresh(); } catch (e) { toast.error((e as Error).message); }
  }
  const list = (items: Pack[], group: string) => (
    <ul className="mt-3 flex flex-wrap gap-2">
      {items.map((i) => (
        <li key={i.name} className="flex items-center gap-1.5 rounded-md bg-muted py-0.5 pr-1 pl-2.5 text-sm">
          <span>{i.name}</span>
          {i.version && <span className="text-muted-foreground">{bytes(i.size)}</span>}
          <button type="button" disabled={running} aria-label={`Retirer ${i.name}`} title={`Retirer ${i.name}`}
            className="flex size-6 items-center justify-center rounded text-muted-foreground hover:bg-background hover:text-foreground disabled:opacity-40"
            onClick={() => confirm({
              title: `Retirer ${i.name} ?`, text: `Il sera enlevé ${group ? `du groupe ${group}` : "du socle"} et désinstallé.`, action: "Retirer",
              run: () => job({ action: "remove", name: i.name, group }),
            })}><X className="size-3.5" /></button>
        </li>
      ))}
    </ul>
  );

  return (
    <>
      <PageTitle title="Packages des TP">
        {d.total} packages installés dans {shortPath(d.project)}, soit {bytes(d.size)}. Il reste {bytes(d.free)} sur le disque.
      </PageTitle>
      {d.free < 1.5e9 && <p className="mb-4 rounded-lg border border-gold p-3 text-sm text-gold">Moins de 1,5 Go libre : décoche un groupe avant d'en ajouter un gros.</p>}

      <section className="mb-4 rounded-xl border bg-card p-4">
        <h2 className="font-medium">Socle</h2>
        <p className="text-sm text-muted-foreground">Toujours installé : Jupyter, calcul, tableaux et graphiques</p>
        {list(d.base, "")}
      </section>

      <ul className="grid gap-4 md:grid-cols-2">
        {d.groups.map((g) => {
          const on = wanted.has(g.name), forced = on && !chosen.has(g.name);
          return (
            <li key={g.name} className={cn("rounded-xl border bg-card p-4 transition-colors", on && "border-primary/60")}>
              <div className="flex items-start gap-3">
                <Checkbox id={`g-${g.name}`} className="mt-0.5 size-5" checked={on} disabled={running || forced}
                  onCheckedChange={(v) => { const s = new Set(chosen); if (v) s.add(g.name); else s.delete(g.name); setChoice(s); }} />
                <div className="min-w-0 flex-1">
                  <Label htmlFor={`g-${g.name}`} className="text-base">{g.name}</Label>
                  <p className="text-sm text-muted-foreground">{ABOUT[g.name]}{g.includes.length > 0 && `, avec ${g.includes.join(", ")}`}</p>
                </div>
                <span className={cn("text-sm", g.installed ? "text-ok" : "text-muted-foreground")}>{g.installed ? "Installé" : "Non installé"}</span>
              </div>
              {list(g.packages, g.name)}
            </li>
          );
        })}
      </ul>

      {changed && !running && (
        <div role="status" className="scene sticky bottom-20 z-20 mt-4 flex flex-wrap items-center gap-3 rounded-xl p-4 text-white shadow-lg md:bottom-4">
          <p className="min-w-48 flex-1">{[plus.length && `À installer : ${plus.join(", ")}`, minus.length && `À désinstaller : ${minus.join(", ")}`].filter(Boolean).join(". ")}</p>
          <Button variant="ghost" className="text-white hover:bg-white/15 hover:text-white dark:hover:bg-white/15" onClick={() => setChoice(null)}>Annuler</Button>
          <Button onClick={() => job({ action: "sync", groups: [...wanted] })}>Appliquer</Button>
        </div>
      )}

      <form className="mt-8 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); job({ action: "add", name, group: target === "socle" ? "" : target }); setName(""); }}>
        <div className="grid min-w-48 flex-1 gap-2"><Label htmlFor="pack">Ajouter un package</Label><Input id="pack" required placeholder="plotly" value={name} onChange={(e) => setName(e.target.value)} /></div>
        <div className="grid gap-2">
          <Label htmlFor="where">Où</Label>
          <Select value={target} onValueChange={setTarget}>
            <SelectTrigger id="where" className="w-40"><SelectValue /></SelectTrigger>
            <SelectContent>{["socle", ...d.groups.map((g) => g.name)].map((g) => <SelectItem key={g} value={g}>{g}</SelectItem>)}</SelectContent>
          </Select>
        </div>
        <Button type="submit" variant="outline" disabled={running}><Plus />Ajouter</Button>
      </form>

      {d.job.title && (
        <section className="mt-8" aria-live="polite">
          <h2 className="mb-2 flex items-center gap-2 font-medium">
            {running && <LoaderCircle className="size-4 animate-spin text-gold" aria-hidden />}
            {d.job.title}{running ? " en cours" : d.job.ok ? " : terminé" : " : échec"}
          </h2>
          <Log text={d.job.log} className="h-64" />
        </section>
      )}
    </>
  );
}
