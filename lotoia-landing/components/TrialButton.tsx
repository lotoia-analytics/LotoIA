import { freeTrialUrl } from "@/lib/company";

type TrialButtonProps = {
  className?: string;
  children?: React.ReactNode;
};

export function TrialButton({
  className = "",
  children = "Testar grátis por 1 dia",
}: TrialButtonProps) {
  return (
    <a
      href={freeTrialUrl()}
      target="_blank"
      rel="noopener noreferrer"
      className={`botao ${className}`}
    >
      {children}
    </a>
  );
}
