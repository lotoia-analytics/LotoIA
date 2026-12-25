import { html, useState } from '../vendor/htm-preact.js';
import { betPath, cards, day, downloadCsv, go, lotText, money, plural, two, useApi } from '../core.js';
import { Big, Chips, Copy, Load, Numbers, Select } from '../ui.js';
import { Apostar } from './apostar.js';

const SITUATIONS = { premiado: ['Premiado', 'good'], sem_premio: ['Sem prêmio', 'muted'], a_conferir: ['A conferir', 'warn'], fora: ['Fora da conferência', 'muted'] };
const SHOWN = 30;
const situation = (lot) => (lot.situation === 'premiado' ? plural(lot.prized, 'premiado', 'premiados') : SITUATIONS[lot.situation][0]);

const about = (lot) => {
  if (lot.situation === 'premiado') return `${cards(lot.prized)} com prêmio no concurso ${lot.contest}: ${money(lot.value)} no total.`;
  if (lot.situation === 'sem_premio') return `Nenhum cartão premiado no concurso ${lot.contest}.`;
  if (lot.situation === 'fora') return 'Este lote não entra na conferência oficial.';
  return lot.contest ? `Todos os cartões, para o concurso ${lot.contest}.` : 'Todos os cartões, sem concurso definido.';
};

const Detail = ({ id }) => {
  const view = useApi(`lots/${id}`);
  return html`<section class="box" style="flex: 1.8 1 420px"><${Load} from=${view}>${(lot) => {
    const checked = lot.drawn.length > 0;
    const rows = checked ? lot.prized_cards : lot.all_cards.map((numbers, i) => ({ card: i + 1, numbers }));
    return html`<div class="stack tight"><h2>${lotText(lot)}</h2><p class="muted">Gerado em ${day(lot.date)}. ${about(lot)}</p>
        ${lot.bets > 0 && html`<p><strong>${lot.bets} de ${cards(lot.cards)} apostados</strong>, ${money(lot.spent)} gastos.</p>`}</div>
      ${lot.can_bet && html`<div><a class="btn" href=${betPath(lot.id)}>${lot.bets === lot.cards ? 'Ver apostas' : lot.bets ? 'Continuar apostando' : 'Apostar'}</a></div>`}
      <div class="chips">${lot.ready && html`<a class="chip on" href="#/conferir/lote/${lot.id}">Conferir</a>`}<a class="chip" href="#/cobertura/${lot.id}">Ver cobertura</a>
        <${Copy} key=${`lote-${lot.id}`} kind="chip" cards=${lot.all_cards} label="Copiar lote" />
        ${rows.length > 0 && html`<button type="button" class="chip" onClick=${() => downloadCsv(`lote-${lot.id}`, ['Cartão', 'Dezenas', 'Apostado', 'Acertos', 'Prêmio'], rows.map((r) => [r.card, r.numbers.map(two).join(' '), lot.bet_cards.includes(r.card) ? 'Sim' : '', r.hits, checked ? money(r.value) : '']))}>Baixar CSV</button>`}</div>
      <div class="stack" style="gap: 12px">${rows.map((row) => html`<div key=${row.card} class="card-line"><strong>Cartão ${row.card}${lot.bet_cards.includes(row.card) && html`<br /><span class="good small">✓ Apostado</span>`}<${Copy} kind="chip" cards=${[row.numbers]} label="Copiar" /></strong><${Numbers} numbers=${row.numbers} drawn=${lot.drawn} />${checked && html`<span class="good" style="font-weight: 700">${row.hits} acertos, ${money(row.value)}</span>`}</div>`)}</div>`;
  }}<//></section>`;
};

const Totals = ({ lots }) => {
  const prized = lots.filter((lot) => lot.prized > 0);
  const checked = lots.filter((lot) => lot.situation === 'premiado' || lot.situation === 'sem_premio');
  return html`<section class="box row" style="gap: 20px 48px">
    <${Big} value=${lots.length}>${lots.length === 1 ? 'lote' : 'lotes'}<//>
    <${Big} value=${`${prized.length} de ${checked.length}`}>lotes conferidos com prêmio<//>
    <${Big} value=${prized.reduce((sum, lot) => sum + lot.prized, 0)}>cartões premiados<//>
    <${Big} value=${prized.length ? Math.max(...prized.map((lot) => lot.best)) : '—'}>acertos no melhor cartão<//>
  </section>`;
};

function Lots({ lots, picked }) {
  const [status, setStatus] = useState('todos');
  const [size, setSize] = useState('0');
  const [generator, setGenerator] = useState('todos');
  const [shown, setShown] = useState(SHOWN);
  const rows = lots.filter((lot) => (status === 'todos' || lot.situation === status) && (size === '0' || lot.size === Number(size)) && (generator === 'todos' || lot.spread === (generator === 'atual')));
  const current = lots.find((lot) => String(lot.id) === picked) ?? rows[0];
  const pick = (setter) => (value) => { setter(value); setShown(SHOWN); if (picked) go('historico'); };
  const sizes = [...new Set(lots.map((lot) => lot.size))].sort((a, b) => a - b);
  const table = () => downloadCsv('lotes', ['Lote', 'Data', 'Cartões', 'Dezenas', 'Concurso', 'Situação', 'Premiados', 'Melhor', 'Prêmio'], rows.map((lot) => [lot.id, day(lot.date), lot.cards, lot.size, lot.contest, SITUATIONS[lot.situation][0], lot.prized, lot.best, lot.prized ? money(lot.value) : '']));
  return html`
    <${Totals} lots=${lots} />
    <div class="row" style="gap: 12px 24px; align-items: flex-end">
      <${Chips} label="Situação" options=${[['todos', 'Todos'], ...Object.entries(SITUATIONS).filter(([key]) => lots.some((lot) => lot.situation === key)).map(([key, [name]]) => [key, name])]} value=${status} onPick=${pick(setStatus)} />
      ${sizes.length > 1 && html`<${Select} id="hsize" label="Tamanho" options=${[['0', 'Qualquer'], ...sizes.map((n) => [n, `${n} dezenas`])]} value=${size} onPick=${pick(setSize)} />`}
      ${new Set(lots.map((lot) => lot.spread)).size > 1 && html`<${Select} id="hgen" label="Gerador" options=${[['todos', 'Qualquer'], ['atual', 'Atual'], ['anterior', 'Anterior']]} value=${generator} onPick=${pick(setGenerator)} />`}
      <button type="button" class="btn soft" disabled=${!rows.length} onClick=${table}>Baixar CSV</button>
    </div>
    <div class="row">
      <section class="box stack" style="flex: 1 1 340px; gap: 4px; padding: 14px">
        ${rows.slice(0, shown).map((lot) => html`<button key=${lot.id} type="button" class="pick ${lot === current ? 'on' : ''}" aria-pressed=${String(lot === current)} onClick=${() => go('historico', lot.id)}>
          <span style="flex: 1 1 150px"><strong>Lote ${lot.id}</strong><br /><span class="muted small">${cards(lot.cards)} de ${lot.size}${lot.contest ? `, concurso ${lot.contest}` : ''}</span>${lot.bets > 0 && html`<br /><span class="muted small">${lot.bets} apostados, ${money(lot.spent)}</span>`}</span>
          <span style="text-align: right; margin-left: auto"><strong class=${SITUATIONS[lot.situation][1]}>${situation(lot)}</strong>${lot.prized > 0 && html`<br /><span class="muted small">melhor ${lot.best}, ${money(lot.value)}</span>`}</span>
        </button>`)}
        ${shown < rows.length && html`<button type="button" class="btn soft" onClick=${() => setShown((n) => n + SHOWN)}>Ver mais lotes</button>`}
        ${!rows.length && html`<p class="muted" style="padding: 14px">Nenhum lote com esses filtros.</p>`}
      </section>
      ${current && html`<${Detail} id=${current.id} />`}
    </div>`;
}

export function Historico({ route }) {
  return route[1] === 'apostar' ? html`<${Apostar} key=${route[0]} id=${route[0]} />` : html`<${Lotes} route=${route} />`;
}

function Lotes({ route }) {
  const lots = useApi('lots');
  return html`<div class="page"><h1>Histórico</h1><${Load} from=${lots}>${(all) => all.length ? html`<${Lots} lots=${all} picked=${route[0]} />` : html`<p class="muted">Nenhum lote ainda.</p>`}<//></div>`;
}
