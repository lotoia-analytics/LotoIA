import { TrialButton } from "@/components/TrialButton";
import { Volante } from "@/components/Volante";
import { FREE_TRIAL } from "@/lib/company";
import { formatPrice, PLANS } from "@/lib/plans";

type HeroProps = {
  onSubscribe: () => void;
};

export function Hero({ onSubscribe }: HeroProps) {
  return (
    <section className="bg-azul text-white">
      <div className="container-site grid items-center gap-[clamp(32px,6vw,88px)] py-[clamp(44px,6vw,84px)] lg:grid-cols-[1.08fr_1fr]">
        <div>
          <h1 className="font-display text-[clamp(39px,5.3vw,70px)] font-black leading-[1.04] tracking-[-0.025em]">
            Seus jogos da Lotofácil chegam pelo WhatsApp
          </h1>
          <p className="mb-8 mt-6 max-w-[33em] text-[clamp(18px,1.6vw,21px)] leading-normal">
            O LotoIA analisa mais de 3.700 concursos oficiais e monta seus cartões de 15 dezenas.
            Você pede por mensagem e recebe na própria conversa.
          </p>
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <TrialButton className="bg-white text-azul hover:bg-nevoa" />
            <button
              type="button"
              onClick={onSubscribe}
              className="botao !border-white hover:bg-white/15"
            >
              Assinar por R$ {formatPrice(PLANS[0].price)}
            </button>
          </div>
          <p className="mt-[18px] max-w-[34em]">
            O teste tem {FREE_TRIAL.games} jogos, sem pagar e sem cadastrar cartão. Um teste por
            número.
          </p>
        </div>
        <Volante />
      </div>
    </section>
  );
}
