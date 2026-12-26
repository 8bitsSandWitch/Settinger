import type { AppState } from "@/lib/api";
import { cn } from "@/lib/utils";

export const STATES: Record<AppState, { label: string; text: string; plate: string }> = {
  running: { label: "En marche", text: "text-ok", plate: "bg-primary text-primary-foreground border-primary" },
  external: { label: "En marche, via un terminal", text: "text-ok", plate: "bg-primary text-primary-foreground border-primary" },
  starting: { label: "Démarre, port pas encore ouvert", text: "text-gold", plate: "border-gold text-gold border-dashed" },
  installing: { label: "Installation des dépendances", text: "text-gold", plate: "border-gold text-gold border-dashed" },
  failed: { label: "Arrêtée sur une erreur", text: "text-bad", plate: "border-bad text-bad" },
  stopped: { label: "Arrêtée", text: "text-muted-foreground", plate: "bg-muted text-muted-foreground" },
};

export function Plate({ port, state, className }: { port: number | null | undefined; state: AppState; className?: string }) {
  return (
    <span className={cn("flex h-11 w-[72px] shrink-0 items-center justify-center rounded-md border text-lg font-bold tabular-nums transition-colors", STATES[state].plate, className)}>
      {port ?? "–"}
    </span>
  );
}
