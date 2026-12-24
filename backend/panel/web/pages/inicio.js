import { html, useEffect, useState } from '../vendor/htm-preact.js';
import { cards, go, pct, useApi } from '../core.js';
import { cycleNote, cycleText, insideText, Load, Numbers, Result } from '../ui.js';
import { CHECK_ACTION } from './conferir.js';
import { QUERIES } from './consultas.js';

const COMING_SOON = [['Mega-Sena', '#209869'], ['Quina', '#5b4bd6'], ['Lotomania', '#f78100'], ['Dupla Sena', '#d0384d'], ['Timemania', '#00a54f'], ['Dia de Sorte', '#cb852b'], ['Super Sete', '#a8cf45'], ['+Milionária', '#6166c9']];
const BRAZIL = { timeZone: 'America/Sao_Paulo' };

const timeLeft = (until, now) => {
  const minutes = Math.max(0, Math.floor((until - now) / 60000));
  const [d, h, m] = [Math.floor(minutes / 1440), Math.floor(minutes / 60) % 24, minutes % 60];
  if (d) return `${d} d ${h} h`;
  return h ? `${h} h ${String(m).padStart(2, '0')} min` : `${m} min`;
};
const when = (moment, now) => {
  const date = (value) => value.toLocaleDateString('pt-BR', BRAZIL);
  const hour = moment.toLocaleTimeString('pt-BR', { ...BRAZIL, hour: '2-digit', minute: '2-digit' }).replace(':00', 'h').replace(':', 'h');
  if (date(moment) === date(now)) return `hoje, ${hour}`;
  if (date(moment) === date(new Date(now.getTime() + 864e5))) return `amanhã, ${hour}`;
  return `${moment.toLocaleDateString('pt-BR', { ...BRAZIL, weekday: 'long' })}, ${hour}`;
};

function Lotteries({ next, reload }) {
  const [now, setNow] = useState(() => new Date());
  const [draw, close] = [new Date(next.draw_at), new Date(next.bets_close_at)];
  const [closed, drawn] = [now >= close, now >= draw];
  useEffect(() => { const timer = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(timer); }, []);
  // Depois do sorteio, procura o resultado a cada 5 minutos.
  useEffect(() => {
    if (!drawn) return undefined;
    const timer = setInterval(reload, 300000);
    return () => clearInterval(timer);
  }, [drawn]);
  return html`<div class="lotteries scroll">
    <div class="lottery on">
      <p style="font-weight: 700">Lotofácil${next.contest ? `, concurso ${next.contest}` : ''}</p>
      <p style="font-size: 20px; font-weight: 800">${drawn ? 'Aguardando o resultado' : `Faltam ${timeLeft(draw, now)}`}</p>
      <p class="small">Sorteio ${when(draw, now)}. ${closed ? 'Apostas encerradas' : `Apostas até ${when(close, now)}`}.</p>
    </div>
    ${COMING_SOON.map(([name, color]) => html`<div key=${name} class="lottery"><i style=${{ background: color }}></i><p style="font-weight: 600">${name}</p><p class="muted small">Em breve</p></div>`)}
  </div>`;
}

const Performance = ({ rows }) => html`<section class="box stack" style="flex: 2 1 420px">
  <h2>Premiados por tamanho de cartão</h2>
  ${rows.length === 0 ? html`<p class="muted">Aparece depois da primeira conferência.</p>` : html`<div class="scroll"><table style="min-width: 560px">
    <thead><tr><th scope="col">Cartão</th><th scope="col">Lotes</th><th scope="col">Premiados</th><th scope="col">Taxa</th><th scope="col">Ao acaso</th><th scope="col">Melhor</th></tr></thead>
    <tbody>${rows.map((row) => html`<tr key="${row.size}-${row.spread}">
      <th scope="row" style="font-weight: 600">${row.size} dezenas${!row.spread && html`<br /><span class="muted small" style="font-weight: 500">gerador anterior</span>`}</th>
      <td>${row.lots}</td><td>${row.prized} de ${row.cards}</td><td><strong>${pct(row.prized / row.cards)}</strong></td><td>${pct(row.chance)}</td><td>${row.best ?? '–'}</td>
    </tr>`)}</tbody>
  </table></div>`}
  <p class="muted small">Compare cada linha com o acaso, não com outro tamanho de cartão.</p>
</section>`;

function Waiting({ lots }) {
  const ready = lots.filter((lot) => lot.ready);
  const lot = ready[0] ?? lots[0];
  const [title, detail, button, action] = ready.length > 1
    ? [`${ready.length} lotes já podem ser conferidos`, 'O resultado oficial já está no banco.', 'Ir para Conferir', () => go('conferir')]
    : ready.length ? [`Lote ${lot.id} já pode ser conferido`, `${cards(lot.cards)} de ${lot.size} dezenas, para o concurso ${lot.contest}.`, 'Conferir agora', () => go('conferir', CHECK_ACTION, lot.id)]
    : lot ? [`Lote ${lot.id} espera o concurso ${lot.contest ?? ''}`, 'A conferência é automática, depois do sorteio.', 'Ver no Histórico', () => go('historico', lot.id)]
    : ['Nenhum lote a conferir', 'Gere um lote para o próximo concurso.', 'Gerar jogos', () => go('gerar')];
  return html`<section class="box brand stack" style="flex: 1 1 260px"><h2>${title}</h2><p>${detail}</p><button type="button" class="btn white" onClick=${action}>${button}</button></section>`;
}

const subtitle = ({ contest, lots, cards: total }) => `Concurso ${contest}, ${lots.length === 1 ? `lote ${lots[0]}` : `lotes ${lots.slice().sort((a, b) => a - b).join(', ')}`} com ${cards(total)}`;

export function Inicio() {
  const home = useApi('home');
  return html`<${Load} from=${home}>${(data) => html`
    <${Lotteries} next=${data.next} reload=${home.reload} />
    ${data.result
      ? html`<${Result} subtitle=${subtitle(data.result)} prized=${data.result.prized} value=${data.result.value} drawn=${data.result.drawn} showLot=${data.result.lots.length > 1} />`
      : html`<section class="box stack"><h1>Nenhum lote conferido ainda</h1><p class="muted">Gere um lote e confira depois do sorteio.</p></section>`}
    <section class="box stack">
      <h2>Consultas</h2>
      <div class="row" style="gap: 16px 40px">
        <div class="stack tight" style="flex: 1 1 300px"><p class="muted">Concurso ${data.latest_contest.contest}, ${data.latest_contest.date}. ${insideText(data.latest_contest.checks)}.</p><${Numbers} numbers=${data.latest_contest.numbers} drawn=${data.latest_contest.numbers} /></div>
        <div class="stack tight" style="flex: 1 1 300px"><p style="font-weight: 600">${cycleText(data.cycle)}</p><p class="muted small">${cycleNote(data.cycle)}</p></div>
      </div>
      <div class="doors">${QUERIES.map(({ path, name, about }) => html`<a key=${path} class="door" href="#/${path}"><strong>${name}</strong><br /><span class="muted small">${about}</span></a>`)}</div>
    </section>
    <div class="row"><${Performance} rows=${data.performance} /><${Waiting} lots=${data.waiting} /></div>
    <${Totals} totals=${data.totals} />
  `}<//>`;
}

const Totals = ({ totals }) => totals.checked > 0 && html`<section class="box stack">
  <h2>Desde o início: ${totals.prized} de ${totals.checked} cartões premiados</h2>
  <div class="row" style="gap: 16px 40px">${Object.entries(totals.tiers).map(([hits, count]) => html`<div key=${hits}><p class="big">${count}</p><p class="muted">com ${hits} acertos</p></div>`)}</div>
</section>`;
