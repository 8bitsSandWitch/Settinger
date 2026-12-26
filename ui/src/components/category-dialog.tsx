import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export type Naming = { title: string; text: string; value: string; save: (name: string) => Promise<unknown> };

/** Demande un nom de catégorie, pour en créer une ou la renommer. */
export function CategoryDialog({ naming, onClose }: { naming: Naming | null; onClose: () => void }) {
  const [error, setError] = useState("");
  const close = () => { setError(""); onClose(); };
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try { await naming!.save(String(new FormData(e.currentTarget).get("name"))); close(); } catch (x) { setError((x as Error).message); }
  }
  return (
    <Dialog open={!!naming} onOpenChange={(o) => !o && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{naming?.title}</DialogTitle>
          <DialogDescription>{naming?.text}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4">
          <div className="grid gap-2">
            <Label htmlFor="category-name">Nom</Label>
            <Input id="category-name" name="name" required maxLength={40} placeholder="Clients, Perso, Cours" defaultValue={naming?.value} />
          </div>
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
