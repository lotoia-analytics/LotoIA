// A fileira de loterias no topo: Lotofácil da Caixa e Lotofácil Turbo, cada uma com a sua tela.
import { html, useEffect, useRef, useState } from '../vendor/htm-preact.js';

const COMING_SOON = [['Mega-Sena', '#209869'], ['Quina', '#5b4bd6'], ['Lotomania', '#f78100'], ['Dupla Sena', '#d0384d'], ['Timemania', '#00a54f'], ['Dia de Sorte', '#cb852b'], ['Super Sete', '#a8cf45'], ['+Milionária', '#6166c9']];
const BRAZIL = { timeZone: 'America/Sao_Paulo' };

export const timeLeft = (until, now) => {
  const minutes = Math.max(0, Math.floor((until - now) / 60000));
  const [d, h, m] = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24, minutes % 60];
  if (d) return `${d} d ${h} h`;
  return h ? `${h} h ${String(m).padStart(2, '0')} min` : `${m} min`;
};
export const clock = (moment) => moment.toLocaleTimeString('pt-BR', { ...BRAZIL, hour: '2-digit', minute: '2-digit' }).replace(':00', 'h').replace(':', 'h');
export const when = (moment, now) => {
  const date = (value) => value.toLocaleDateString('pt-BR', BRAZIL);
  if (date(moment) === date(now)) return `hoje, ${clock(moment)}`;
  if (date(moment) === date(new Date(now.getTime() + 864e5))) return `amanhã, ${clock(moment)}`;
  return `${moment.toLocaleDateString('pt-BR', { ...BRAZIL, weekday: 'long' })}, ${clock(moment)}`;
};

export function useNow(every) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const timer = setInterval(() => setNow(new Date()), every); return () => clearInterval(timer); }, [every]);
  return now;
}

// Horários que ainda não passaram.
export const openSlots = (slots, now) => slots.filter((slot) => new Date(slot.at) > now);

// Só a loteria aberta mostra os detalhes; a outra é a porta para a tela dela.
export function Lotteries({ active, caixa, turbo, reload }) {
  const now = useNow(15000);
  const [draw, close] = [new Date(caixa.draw_at), new Date(caixa.bets_close_at)];
  const [closed, drawn] = [now >= close, now >= draw];
  const [next] = openSlots(turbo, now);
  // No celular só cabe uma por vez: começa pela que está aberta.
  const row = useRef(null);
  useEffect(() => { const card = row.current.querySelector('.on'); const start = card.offsetLeft - row.current.offsetLeft; if (start + card.offsetWidth > row.current.clientWidth) row.current.scrollLeft = start; }, []);
  // Depois do sorteio da Caixa, procura o resultado a cada 5 minutos.
  useEffect(() => {
    if (!drawn) return undefined;
    const timer = setInterval(reload, 300000);
    return () => clearInterval(timer);
  }, [drawn]);
  return html`<nav class="lotteries scroll" aria-label="Loterias" ref=${row}>
    <a class="lottery caixa ${active === 'caixa' ? 'on' : ''}" href="#/inicio" aria-current=${active === 'caixa' ? 'page' : 'false'}>
      <p style="font-weight: 700">Lotofácil${caixa.contest ? `, concurso ${caixa.contest}` : ''}</p>
      <p style="font-size: 20px; font-weight: 800">${drawn ? 'Aguardando o resultado' : `Faltam ${timeLeft(draw, now)}`}</p>
      <p class="small">Sorteio ${when(draw, now)}. ${closed ? 'Apostas encerradas' : `Apostas até ${when(close, now)}`}.</p>
    </a>
    <a class="lottery turbo ${active === 'turbo' ? 'on' : ''}" href="#/turbo" aria-current=${active === 'turbo' ? 'page' : 'false'}>
      <p style="font-weight: 700">Lotofácil Turbo</p>
      ${next && html`<p style="font-size: 20px; font-weight: 800">${new Date(next.at) - now < 60000 ? 'Menos de 1 min' : `Faltam ${timeLeft(new Date(next.at), now)}`}</p>
        <p class="small">Para apostar no sorteio das ${clock(new Date(next.at))}.</p>`}
    </a>
    ${COMING_SOON.map(([name, color]) => html`<div key=${name} class="lottery"><i style=${{ background: color }}></i><p style="font-weight: 600">${name}</p><p class="muted small">Em breve</p></div>`)}
  </nav>`;
}
