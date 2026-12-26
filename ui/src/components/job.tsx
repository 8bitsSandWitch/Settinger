import { LoaderCircle } from "lucide-react";
import { useEffect, useRef } from "react";
import { toast } from "sonner";
import { Log } from "@/components/log";
import type { Job } from "@/lib/api";

/** Opération en cours sur les packages : ouverte pendant le travail ou après un échec. */
export function JobCard({ job }: { job: Job }) {
  if (!job.title) return null;
  return (
    <details open={job.running || !job.ok} className="mb-4 rounded-xl border bg-card p-4" aria-live="polite">
      <summary className="cursor-pointer font-medium">
        {job.running && <LoaderCircle className="mr-2 inline size-4 animate-spin text-gold" aria-hidden />}
        {job.title}{job.running ? " en cours" : job.ok ? " : terminé" : " : échec"}
      </summary>
      <Log text={job.log} className="mt-3 h-64" />
    </details>
  );
}

/** Prévient à la fin d'une opération, puis appelle `after`. */
export function useJobEnd(job: Job | undefined, after?: () => void) {
  const was = useRef(false);
  const running = job?.running ?? false;
  useEffect(() => {
    if (was.current && !running && job) {
      if (job.ok) toast.success(`${job.title} : terminé`); else toast.error(`${job.title} : échec. Détails dans le journal.`);
      after?.();
    }
    was.current = running;
  }, [running]); // eslint-disable-line
}
