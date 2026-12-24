import { TrialButton } from "@/components/TrialButton";
import { formatPrice, PLANS } from "@/lib/plans";

type PlansProps = {
  onSubscribe: () => void;
};

export function Plans({ onSubscribe }: PlansProps) {
  const plan = PLANS[0];
  const price = formatPrice(plan.price);
  const items = [
    `Até ${plan.dailyGames} jogos por dia, de 15 dezenas`,
    "Aviso dos seus acertos no WhatsApp",
    `Cada PIX libera ${plan.subscriptionDays} dias`,
    "Sem cobrança automática",
  ];

  return (
    <section id="planos" className="bg-violeta">
      <div className="container-site grid items-center gap-x-[clamp(32px,6vw,88px)] gap-y-10 py-[clamp(60px,7.5vw,104px)] lg:grid-cols-2">
        <div>
          <p className="flex items-start whitespace-nowrap font-display text-[clamp(82px,12.5vw,172px)] font-black leading-[0.9] tracking-[-0.055em]">
            <span className="mr-[0.2em] mt-[0.1em] text-[0.32em] tracking-tight">R$</span>
            {price}
          </p>
          <p className="mt-4 font-display text-[26px] font-extrabold leading-tight">
            por mês, no plano único
          </p>
        </div>
        <div>
          <h2 className="titulo">Um plano, tudo incluído</h2>
          <ul className="mb-8 mt-[26px] text-lg font-medium">
            {items.map((item) => (
              <li key={item} className="border-b-2 border-noite/20 py-[13px]">
                {item}
              </li>
            ))}
          </ul>
          <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap">
            <button
              type="button"
              onClick={onSubscribe}
              className="botao bg-noite text-white hover:bg-[#141c5c]"
            >
              Assinar por R$ {price}
            </button>
            <TrialButton className="!border-noite hover:bg-noite/10" />
          </div>
        </div>
      </div>
    </section>
  );
}
