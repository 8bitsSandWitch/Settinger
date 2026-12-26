import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

/** `targets` : [valeur, libellé], vide s'il n'y a qu'un endroit. `add` lève une erreur si la demande est refusée. */
export function AddPackage({ open, onClose, targets, example, add }: {
  open: boolean; onClose: () => void; targets: [string, string][]; example: string; add: (name: string, target: string) => Promise<void>;
}) {
  const [target, setTarget] = useState(targets[0]?.[0] ?? "");
  const [error, setError] = useState("");
  const close = () => { setError(""); onClose(); };
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try { await add(String(new FormData(e.currentTarget).get("name")).trim(), target); close(); } catch (x) { setError((x as Error).message); }
  }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Ajouter un package</DialogTitle>
          <DialogDescription>Il est téléchargé et installé tout de suite. La progression s'affiche en haut de la page.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="grid gap-4">
          <div className="grid gap-2">
            <Label htmlFor="pack">Nom du package</Label>
            <Input id="pack" name="name" required placeholder={example} autoComplete="off" spellCheck={false} />
          </div>
          {targets.length > 0 && (
            <div className="grid gap-2">
              <Label htmlFor="where">Où le ranger</Label>
              <Select value={target} onValueChange={setTarget}>
                <SelectTrigger id="where" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>{targets.map(([v, label]) => <SelectItem key={v} value={v}>{label}</SelectItem>)}</SelectContent>
              </Select>
            </div>
          )}
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={close}>Annuler</Button>
            <Button type="submit">Installer</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
