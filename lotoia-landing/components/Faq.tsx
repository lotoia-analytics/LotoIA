import { FREE_TRIAL } from "@/lib/company";
import { PLANS } from "@/lib/plans";

const QUESTIONS = [
  {
    question: "O LotoIA garante prêmio?",
    answer:
      "Não. A Lotofácil é um sorteio, e resultados passados não garantem resultados futuros. O LotoIA usa a análise dos concursos para montar os jogos. Jogue com responsabilidade.",
  },
  {
    question: "O LotoIA registra a aposta para mim?",
    answer:
      "Não. O LotoIA gera as dezenas, e você registra a aposta nos canais oficiais da loteria.",
  },
  {
    question: "Como funciona o teste grátis?",
    answer: `São ${FREE_TRIAL.games} jogos em ${FREE_TRIAL.hours} horas, um teste por número de WhatsApp. Se o resultado sair depois disso, o teste continua até lá para você receber seus acertos.`,
  },
  {
    question: "A assinatura renova sozinha?",
    answer: `Não. Cada PIX libera ${PLANS[0].subscriptionDays} dias. Para continuar, você faz outro PIX, e os dias que ainda faltavam são mantidos.`,
  },
  {
    question: "Preciso instalar algum aplicativo?",
    answer: "Não. Você pede, recebe e confere os jogos no WhatsApp que já usa.",
  },
];

export function Faq() {
  return (
    <section
      id="duvidas"
      className="container-site grid gap-x-[clamp(32px,7vw,110px)] gap-y-8 py-[clamp(64px,8vw,112px)] lg:grid-cols-[0.8fr_1.2fr]"
    >
      <h2 className="titulo">Antes de começar</h2>
      <div>
        {QUESTIONS.map((item, index) => (
          <details key={item.question} open={index === 0} className="group border-b-2 border-nevoa">
            <summary className="flex cursor-pointer list-none items-center justify-between gap-5 py-5 font-display text-xl font-extrabold leading-snug">
              {item.question}
              <span
                aria-hidden
                className="mr-1 h-3 w-3 flex-none -translate-y-0.5 rotate-45 border-b-[3px] border-r-[3px] border-azul transition-transform group-open:translate-y-1 group-open:rotate-[225deg]"
              />
            </summary>
            <p className="max-w-[38em] pb-[22px] pr-10 text-texto">{item.answer}</p>
          </details>
        ))}
      </div>
    </section>
  );
}
