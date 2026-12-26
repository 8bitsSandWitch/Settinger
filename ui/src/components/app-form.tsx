import { useState } from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, shortPath, type LocalApp } from "@/lib/api";

const FIELDS = [
  { id: "name", label: "Nom", placeholder: "Mon projet", required: true },
  { id: "cwd", label: "Dossier", placeholder: "~/Documents/GitHub/mon-projet", required: true },
  { id: "cmd", label: "Commande ou script", placeholder: "pnpm run dev, ./start.sh", required: true },
  { id: "port", label: "Port (facultatif)", placeholder: "3000", required: false },
  { id: "category", label: "Catégorie (facultatif)", placeholder: "Vide : d'après le dossier", required: false },
] as const;

/** `app` : null pour un ajout, undefined quand le formulaire est fermé. */
export function AppForm({ app, categories, onClose, onSaved }: { app: LocalApp | null | undefined; categories: string[]; onClose: () => void; onSaved: () => void }) {
  const [error, setError] = useState("");
  const close = () => { setError(""); onClose(); };
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const d = Object.fromEntries(new FormData(e.currentTarget));
    try {
      await api("/api/app/save", { ...d, id: app?.id });
      toast.success(`${d.name} enregistrée`);
      close();
      onSaved();
    } catch (x) { setError((x as Error).message); }
  }
  return (
    <Dialog open={app !== undefined} onOpenChange={(o) => !o && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{app ? `Modifier ${app.name}` : "Ajouter une app"}</DialogTitle>
          <DialogDescription>Settinger lance la commande dans le dossier, comme dans ton terminal.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4">
          {FIELDS.map((f) => (
            <div key={f.id} className="grid gap-2">
              <Label htmlFor={`f-${f.id}`}>{f.label}</Label>
              <Input id={`f-${f.id}`} name={f.id} placeholder={f.placeholder} required={f.required}
                type={f.id === "port" ? "number" : "text"} min={1} max={65535}
                {...(f.id === "category" && { list: "categories", maxLength: 40, autoComplete: "off" })}
                defaultValue={app ? (f.id === "cwd" ? shortPath(app.cwd) : app[f.id] ?? "") : ""} />
            </div>
          ))}
          <datalist id="categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={close}>Annuler</Button>
            <Button type="submit">Enregistrer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
