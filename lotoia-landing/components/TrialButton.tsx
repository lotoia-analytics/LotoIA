import { freeTrialUrl } from "@/lib/company";

export function TrialButton({ className = "" }: { className?: string }) {
  return (
    <a
      href={freeTrialUrl()}
      target="_blank"
      rel="noopener noreferrer"
      className={`rounded-xl border border-white/25 px-6 py-4 text-center text-base font-semibold text-white transition hover:border-white/60 hover:bg-white/5 ${className}`}
    >
      Testar grátis por 1 dia
    </a>
  );
}
