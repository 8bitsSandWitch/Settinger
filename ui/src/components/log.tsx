import { useLayoutEffect, useRef } from "react";
import { cn } from "@/lib/utils";

/** Journal qui suit la fin, sauf si on est remonté pour lire. */
export function Log({ text, className }: { text: string; className?: string }) {
  const ref = useRef<HTMLPreElement>(null);
  const follow = useRef(true);
  useLayoutEffect(() => {
    if (follow.current && ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [text]);
  return (
    <pre
      ref={ref} tabIndex={0} aria-label="Journal"
      onScroll={(e) => { const p = e.currentTarget; follow.current = p.scrollTop + p.clientHeight >= p.scrollHeight - 30; }}
      className={cn("overflow-auto rounded-lg bg-[#0a0a0b] p-3 font-mono text-xs leading-relaxed break-words whitespace-pre-wrap text-[#cfcdd4]", className)}
    >
      {text.split("\n").map((l, i) => (
        <span key={i} className={/\b(error|erreur|failed|fatal|exception|traceback)\b/i.test(l) ? "text-[#ff9b9e]" : /\bwarn(ing)?\b/i.test(l) ? "text-[#e2bc4a]" : undefined}>{l}{"\n"}</span>
      ))}
    </pre>
  );
}
