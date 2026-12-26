import { Copy, ExternalLink } from "lucide-react";
import { toast } from "sonner";
import type { Scheme } from "@/lib/api";
import { cn } from "@/lib/utils";

const style = "relative z-10 inline-flex w-fit items-center gap-1.5 text-sm text-gold tabular-nums underline-offset-4 hover:underline";

/** Lien localhost, ouvert dans un nouvel onglet. `open` remplace l'ouverture simple (jeton de connexion de Jupyter). */
export function PortLink({ port, scheme, open, className }: { port: number; scheme: Scheme; open?: () => void; className?: string }) {
  if (!scheme) return null;
  const safe = scheme === "https";
  return (
    <a href={`${scheme}://localhost:${port}`} target="_blank" rel="noopener noreferrer"
      title={safe ? "Ouvrir dans un nouvel onglet. Le navigateur peut afficher un avertissement : le certificat est créé sur ce PC." : "Ouvrir dans un nouvel onglet"} className={cn(style, className)}
      onClick={(e) => { if (open && !e.ctrlKey && !e.metaKey && !e.shiftKey) { e.preventDefault(); open(); } }}>
      {safe && "https://"}localhost:{port}<ExternalLink className="size-3.5" aria-hidden /><span className="sr-only">, nouvel onglet</span>
    </a>
  );
}

/** Adresse d'une base de données : elle ne s'ouvre pas dans un navigateur, on la copie. */
export function PortCopy({ port, where }: { port: number; where?: string }) {
  const text = `localhost:${port}`;
  return (
    <button type="button" title="Copier l'adresse" className={style}
      onClick={() => navigator.clipboard.writeText(text).then(() => toast.success(`${text} copié`), () => toast.error("Copie refusée par le navigateur."))}>
      {text}{where && ` ${where}`}<Copy className="size-3.5" aria-hidden /><span className="sr-only">, copier</span>
    </button>
  );
}
