import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";

/** Jauge : rouge à partir de 90 %. */
export function Meter({ label, value, text }: { label: string; value: number | null; text: string }) {
  const pct = Math.round(value ?? 0), high = pct >= 90;
  return (
    <div className="grid content-start gap-1.5">
      <p className="flex justify-between gap-2"><span>{label}</span><span className={cn("tabular-nums", high ? "text-bad" : "text-muted-foreground")}>{text}</span></p>
      <Progress value={pct} aria-label={`${label} : ${text}`} className={cn("h-1.5", high && "[&>[data-slot=progress-indicator]]:bg-destructive")} />
    </div>
  );
}
