import type { ReactNode } from "react";

import { FREE_TRIAL } from "@/lib/company";
import { countHits, EXAMPLE_DRAW, EXAMPLE_GAMES, formatNumber, formatNumbers } from "@/lib/example";
import { PLANS } from "@/lib/plans";

type StepProps = {
  title: string;
  description: string;
  children: ReactNode;
};

function Step({ title, description, children }: StepProps) {
  return (
    <div className="grid gap-x-[clamp(32px,7vw,110px)] gap-y-5 border-t-2 border-nevoa py-9 lg:grid-cols-[0.8fr_1.2fr]">
      <div>
        <h3 className="font-display text-[23px] font-extrabold leading-tight">{title}</h3>
        <p className="mt-2.5 max-w-[27em] text-texto">{description}</p>
      </div>
      <div className="flex min-w-0 flex-col items-start gap-2.5">{children}</div>
    </div>
  );
}

function ClientMessage({ children }: { children: ReactNode }) {
  return (
    <div className="self-end rounded-[22px] rounded-br-[5px] bg-azul px-5 py-3.5 font-semibold text-white">
      {children}
    </div>
  );
}

function BotMessage({ children }: { children: ReactNode }) {
  return (
    <div className="max-w-[500px] rounded-[22px] rounded-bl-[5px] bg-nevoa px-5 py-3.5 tabular-nums">
      {children}
    </div>
  );
}

export function HowItWorks() {
  const hits = EXAMPLE_GAMES.map(countHits);

  return (
    <section id="como-funciona" className="container-site py-[clamp(64px,8vw,112px)]">
      <h2 className="titulo mb-[clamp(36px,5vw,64px)] max-w-[15em]">
        É uma conversa, do pedido ao resultado
      </h2>

      <Step
        title="Comece pelo teste grátis"
        description={`O botão abre o WhatsApp com a mensagem pronta. O LotoIA se apresenta, você responde TESTE, e os ${FREE_TRIAL.games} jogos chegam na conversa.`}
      >
        <ClientMessage>Olá, quero conhecer a LotoIA</ClientMessage>
        <BotMessage>
          Olá! Seja bem-vindo(a) à <strong>LotoIA</strong>. Quer testar grátis por 1 dia? Responda{" "}
          <strong>TESTE</strong>.
        </BotMessage>
        <ClientMessage>TESTE</ClientMessage>
        <BotMessage>
          <strong>Seu teste grátis da LotoIA começou!</strong>
          <br />
          Aqui estão os seus {FREE_TRIAL.games} jogos de 15 dezenas para o próximo concurso.
        </BotMessage>
      </Step>

      <Step
        title="Peça a quantidade que quiser"
        description={`Na assinatura, mande só o número: são até ${PLANS[0].dailyGames} jogos por dia, todos de 15 dezenas.`}
      >
        <ClientMessage>5</ClientMessage>
        <BotMessage>
          {EXAMPLE_GAMES.map((game, index) => (
            <span key={index} className="mt-1.5 block first:mt-0">
              <strong className="block">Jogo {formatNumber(index + 1)}:</strong>
              {formatNumbers(game)}
            </span>
          ))}
        </BotMessage>
      </Step>

      <Step
        title="Receba seus acertos"
        description="Quando sai o resultado do concurso, o LotoIA confere os seus jogos e avisa quantas dezenas você acertou."
      >
        <BotMessage>
          <strong>Saiu o resultado do concurso</strong>
          <span className="block">{formatNumbers(EXAMPLE_DRAW)}</span>
          <strong className="mt-5 block">Seus acertos:</strong>
          {hits.map((count, index) => (
            <span key={index} className="block">
              Jogo {formatNumber(index + 1)}: {count} acertos
            </span>
          ))}
          <span className="mt-5 block">
            Seu melhor jogo fez {Math.max(...hits)} acertos. O prêmio começa em 11.
          </span>
        </BotMessage>
        <p className="text-[15px] text-texto">Conversa de exemplo, com números ilustrativos.</p>
      </Step>
    </section>
  );
}
