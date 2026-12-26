import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const BASE = "socle";

/** `add` lève une erreur si la demande est refusée ; elle s'affiche dans la fenêtre. */
export function AddPackage({ open, onClose, groups, add }: {
  open: boolean; onClose: () => void; groups: string[]; add: (name: string, group: string) => Promise<void>;
}) {
  const [target, setTarget] = useState(BASE);
  const [error, setError] = useState("");
  const close = () => { setError(""); onClose(); };
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    try { await add(String(new FormData(e.currentTarget).get("name")).trim(), target === BASE ? "" : target); close(); } catch (x) { setError((x as Error).message); }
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
            <Input id="pack" name="name" required placeholder="plotly, ou plotly>=6" autoComplete="off" spellCheck={false} />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="where">Où le ranger</Label>
            <Select value={target} onValueChange={setTarget}>
              <SelectTrigger id="where" className="w-full"><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value={BASE}>Socle, toujours installé</SelectItem>
                {groups.map((g) => <SelectItem key={g} value={g}>{g}</SelectItem>)}
              </SelectContent>
            </Select>
          </div>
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
