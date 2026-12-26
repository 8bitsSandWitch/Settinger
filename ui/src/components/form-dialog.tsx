import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const NONE = "aucun";

/** Fenêtre avec formulaire : garde l'erreur du serveur à l'écran. */
export function FormDialog({ open, title, text, action, onClose, submit, children }: {
  open: boolean; title: string; text: string; action: string; onClose: () => void; submit: (f: Record<string, string>) => Promise<unknown>; children: React.ReactNode;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const close = () => { setError(""); onClose(); };
  async function go(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    try { await submit(Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>); close(); } catch (x) { setError((x as Error).message); }
    setBusy(false);
  }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent className="max-h-[calc(100dvh-32px)] overflow-y-auto">
        <DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>{text}</DialogDescription></DialogHeader>
        <form onSubmit={go} className="grid grid-cols-1 gap-4">
          {children}
          {error && <p role="alert" className="text-sm text-bad">{error}</p>}
          <DialogFooter><Button type="button" variant="ghost" onClick={close}>Annuler</Button><Button type="submit" disabled={busy}>{action}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export function Field({ id, label, note, ...input }: { id: string; label: string; note?: string } & React.ComponentProps<"input">) {
  return (
    <div className="grid content-start gap-2">
      <Label htmlFor={`a-${id}`}>{label}</Label>
      <Input id={`a-${id}`} name={id} autoComplete="off" spellCheck={false} {...input} />
      {note && <p className="text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}

export function Choice({ id, label, note, value, set, none, items }: { id: string; label: string; note?: string; value: string; set: (v: string) => void; none?: string; items: [string, string][] }) {
  return (
    <div className="grid grid-cols-1 gap-2">
      <Label htmlFor={`a-${id}`}>{label}</Label>
      <Select value={value || NONE} onValueChange={(v) => set(v === NONE ? "" : v)}>
        <SelectTrigger id={`a-${id}`} className="w-full"><SelectValue /></SelectTrigger>
        <SelectContent>{none && <SelectItem value={NONE}>{none}</SelectItem>}{items.map(([v, l]) => <SelectItem key={v} value={v}>{l}</SelectItem>)}</SelectContent>
      </Select>
      {note && <p className="text-sm text-muted-foreground">{note}</p>}
    </div>
  );
}
