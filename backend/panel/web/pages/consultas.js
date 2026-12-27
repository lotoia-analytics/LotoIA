import { html, useEffect, useRef, useState } from '../vendor/htm-preact.js';
import { api, downloadCsv, oneIn, pct, plural, seq, two, useApi } from '../core.js';
import { Bar, Big, Checks, Chips, cycleNote, cycleText, Failure, Grid25, insideCount, insideText, Load, Select, Tabs } from '../ui.js';

// As mesmas telas servem à Lotofácil e à Lotofácil Turbo, cada uma com o próprio histórico.
const CAIXA = { api: '', base: '', noun: 'concurso', file: 'lotofacil', minSize: 15, chance: (share) => pct(share), chanceText: 'chance de fazer 11 ou mais' };
export const TURBO = { api: 'turbo/', base: 'turbo/', noun: 'sorteio', file: 'lotofacil-turbo', minSize: 17, chance: (share) => oneIn(1 / share), chanceText: 'chance de fazer 15, o único prêmio' };
const title = ({ noun }) => noun[0].toUpperCase() + noun.slice(1);

const LAST_WINDOWS = [10, 20, 30, 50, 100, 300].map((n) => [n, String(n)]);
const ALL = 0;
const WINDOWS = [...LAST_WINDOWS, [ALL, 'Todos']];
const Csv = ({ onClick }) => html`<button type="button" class="btn soft" onClick=${onClick}>Baixar CSV</button>`;
const Windows = ({ lottery, options = WINDOWS, value, onPick }) => html`<div class="stack tight"><p class="muted">Quantos ${lottery.noun}s olhar</p><${Chips} label=${`Quantos ${lottery.noun}s olhar`} options=${options} value=${value} onPick=${onPick} /></div>`;

function Contest({ lottery }) {
  const [contest, setContest] = useState('latest');
  const view = useApi(`${lottery.api}contests/${contest}`);
  // Um número que não existe mostra o aviso, mas não tira da tela o último concurso aberto.
  const shown = useRef(null);
  if (view.data) shown.current = view.data;
  const from = shown.current ? { ...view, data: shown.current, error: null } : view;
  const typed = (event) => { const n = Math.trunc(Number(event.target.value)); if (n > 0) setContest(n); };
  return html`<${Load} from=${from}>${(data) => html`<section class="box row" style="gap: 32px">
    <div class="stack" style="flex: 1 1 280px; max-width: 400px">
      <label class="muted" for="contest">${title(lottery)}</label>
      <div style="display: flex; gap: 10px">
        <button type="button" class="btn soft" aria-label="${title(lottery)} anterior" disabled=${data.contest <= data.first} onClick=${() => setContest(data.contest - 1)}>‹</button>
        <input id="contest" class="field" style="text-align: center; font-weight: 700" type="number" inputmode="numeric" min=${data.first} max=${data.last} value=${data.contest} onChange=${typed} />
        <button type="button" class="btn soft" aria-label="Próximo ${lottery.noun}" disabled=${data.contest >= data.last} onClick=${() => setContest(data.contest + 1)}>›</button>
      </div>
      <${Failure}>${view.error}<//>
      <p class="muted">Sorteado em ${data.date}.</p>
      <${Grid25} state=${(n) => (data.numbers.includes(n) ? 'hit' : '')} />
    </div>
    <div class="stack" style="flex: 1.7 1 380px"><h2>${insideText(data.checks)}</h2><${Checks} checks=${data.checks} /></div>
  </section>`}<//>`;
}

const RECENT_COLUMNS = [['repetidas', 'Repetidas'], ['soma', 'Soma'], ['maior_sequencia', 'Sequência'], ['pares', 'Pares'], ['primos', 'Primos'], ['moldura', 'Moldura']];

function Recent({ lottery }) {
  const [window, setWindow] = useState(20);
  const view = useApi(`${lottery.api}contests/recent?window=${window}`);
  return html`<section class="box stack"><${Windows} lottery=${lottery} options=${LAST_WINDOWS} value=${window} onPick=${setWindow} /><${Load} from=${view}>${(rows) => html`
    <div class="head"><h2>Últimos ${rows.length} ${lottery.noun}s</h2><${Csv} onClick=${() => downloadCsv(`${lottery.file}-ultimos-${lottery.noun}s`, [title(lottery), 'Data', 'Dezenas', ...rows[0].checks.map((c) => c.label)], rows.map((r) => [r.contest, r.date, r.numbers.map(two).join(' '), ...r.checks.map((c) => c.value)]))} /></div>
    <div class="scroll"><table style="min-width: 960px">
      <thead><tr><th scope="col">${title(lottery)}</th><th scope="col">Na faixa</th>${RECENT_COLUMNS.map(([key, name]) => html`<th key=${key} scope="col">${name}</th>`)}<th scope="col">Dezenas</th></tr></thead>
      <tbody>${rows.map((row) => html`<tr key=${row.contest}><th scope="row">${row.contest}</th><td>${insideCount(row.checks)} de ${row.checks.length}</td>
        ${RECENT_COLUMNS.map(([key]) => { const check = row.checks.find((c) => c.key === key); return html`<td key=${key} class=${!check || check.inside ? '' : 'warn'}>${check?.value ?? '–'}</td>`; })}
        <td>${row.numbers.map(two).join(' ')}</td></tr>`)}</tbody>
    </table></div>
    <p class="muted small">Em laranja, fora da faixa normal.</p>`}<//></section>`;
}

const ORDERS = {
  count: ['Mais sorteadas', (a, b) => b.count - a.count || a.number - b.number],
  delay: ['Mais atrasadas', (a, b) => b.delay - a.delay || a.number - b.number],
  number: ['Em ordem', (a, b) => a.number - b.number],
};
const LEVELS = { acima: 'good', esperado: '', abaixo: 'warn' };

function NumbersPage({ lottery }) {
  const [window, setWindow] = useState(50);
  const [order, setOrder] = useState('count');
  const view = useApi(`${lottery.api}numbers?window=${window}`);
  return html`<section class="box stack">
    <div class="row"><${Windows} lottery=${lottery} value=${window} onPick=${setWindow} /><div class="stack tight"><p class="muted">Ordem</p><${Chips} label="Ordem" options=${Object.entries(ORDERS).map(([key, [name]]) => [key, name])} value=${order} onPick=${setOrder} /></div></div>
    <${Load} from=${view}>${(data) => {
      const rows = data.numbers.slice().sort(ORDERS[order][1]);
      return html`<div class="head"><h2>${data.window} ${lottery.noun}s</h2><${Csv} onClick=${() => downloadCsv(`${lottery.file}-dezenas`, ['Dezena', 'Vezes', `% dos ${lottery.noun}s`, 'Atraso', 'Maior atraso', 'Maior sequência'], rows.map((r) => [two(r.number), r.count, pct(r.share), r.delay, r.longest_delay, r.longest_streak]))} /></div>
        <div class="tiles">${rows.map((row) => html`<div key=${row.number} class="tile">
          <p style="display: flex; justify-content: space-between; align-items: baseline"><strong>${two(row.number)}</strong><span class=${LEVELS[row.level]} style="font-weight: 700">${pct(row.share, 0)}</span></p>
          <${Bar} thin share=${row.share} />
          <p class="muted small">saiu ${plural(row.count, 'vez', 'vezes')}<br />atraso ${row.delay}, maior ${row.longest_delay}</p>
        </div>`)}</div>
        <p class="muted small">O esperado é cada dezena sair em 60% dos ${lottery.noun}s. Só ganha cor quem está longe disso além do acaso. Sair muito ou atrasar não muda a chance no próximo sorteio.</p>`;
    }}<//>
  </section>`;
}

function Moves({ lottery }) {
  const [window, setWindow] = useState(20);
  const view = useApi(`${lottery.api}moves?window=${window}`);
  return html`<section class="box stack"><${Load} from=${view}>${(data) => html`
    <div class="stack tight"><h2>${cycleText(data.cycle, lottery.noun)}</h2><p class="muted">${cycleNote(data.cycle, lottery.noun)}</p></div>
    <${Windows} lottery=${lottery} options=${LAST_WINDOWS} value=${window} onPick=${setWindow} />
    <div class="scroll"><table class="moves" style="min-width: 800px"><tbody>${data.draws.map((draw) => html`<tr key=${draw.contest} class=${draw.closed ? 'closed' : ''}><th scope="row">${draw.contest}</th>${seq(1, 25).map((n) => html`<td key=${n}><span class=${draw.numbers.includes(n) ? 'hit' : ''}>${draw.numbers.includes(n) ? two(n) : ''}</span></td>`)}</tr>`)}</tbody>
      <tfoot>${[['Vezes', 'count'], ['Atraso', 'delay'], ['Maior atraso', 'longest_delay'], ['Mais seguidas', 'longest_streak']].map(([name, key]) => html`<tr key=${key} class="muted"><th scope="row" style="font-weight: 500">${name}</th>${data.numbers.slice().sort(ORDERS.number[1]).map((row) => html`<td key=${row.number}>${row[key]}</td>`)}</tr>`)}</tfoot>
    </table></div>
    <p class="muted small">A linha marca o ${lottery.noun} em que um ciclo fechou.</p>`}<//></section>`;
}

function Patterns({ lottery }) {
  const [key, setKey] = useState('repetidas');
  const [window, setWindow] = useState(100);
  const view = useApi(`${lottery.api}patterns?key=${key}&window=${window}`);
  return html`<section class="box"><${Load} from=${view}>${(data) => {
    const name = data.options.find((option) => option.key === key).label;
    return html`<div class="row"><div style="flex: 0 1 360px"><${Select} id="pattern" label="Padrão" options=${data.options.map((o) => [o.key, o.label])} value=${key} onPick=${setKey} /></div><${Windows} lottery=${lottery} value=${window} onPick=${setWindow} /></div>
      <div class="head"><h2>${name}</h2><${Csv} onClick=${() => downloadCsv(`${lottery.file}-${key}`, ['Valor', 'Vezes', `% dos ${lottery.noun}s`, '% ao acaso', `Último ${lottery.noun}`, 'Atraso'], data.rows.map((r) => [r.value, r.count, pct(r.share), r.chance === null ? '' : pct(r.chance), r.last_contest, r.delay]))} /></div>
      <div class="scroll"><table style="min-width: 560px">
        <thead><tr><th scope="col">Valor</th><th scope="col">Vezes</th><th scope="col">Em ${data.window} ${lottery.noun}s</th><th scope="col">Ao acaso</th><th scope="col">Último ${lottery.noun}</th><th scope="col">Atraso</th></tr></thead>
        <tbody>${data.rows.map((row) => html`<tr key=${row.value}><th scope="row">${row.value}</th><td>${row.count}</td><td><strong>${pct(row.share)}</strong></td><td>${row.chance === null ? '–' : pct(row.chance)}</td><td>${row.last_contest ?? '–'}</td><td>${row.delay ?? '–'}</td></tr>`)}</tbody>
      </table></div>`;
  }}<//></section>`;
}

const MAX_SIZE = 23;

function CardPage({ lottery }) {
  const [mine, setMine] = useState([]);
  const [reading, setReading] = useState({ data: null, error: null });
  const full = mine.length >= lottery.minSize;
  useEffect(() => {
    if (!full) return undefined;
    let current = true;
    api(`${lottery.api}card`, { numbers: mine }).then((data) => current && setReading({ data, error: null }), (error) => current && setReading({ data: null, error: error.message }));
    return () => { current = false; };
  }, [mine]);
  const toggle = (n) => setMine((list) => (list.includes(n) ? list.filter((x) => x !== n) : list.length < MAX_SIZE ? [...list, n].sort((a, b) => a - b) : list));
  const { data, error } = reading;
  return html`<section class="box row" style="gap: 32px">
    <div class="stack" style="flex: 1 1 280px; max-width: 400px">
      <h2>${mine.length === 1 ? '1 dezena marcada' : `${mine.length} dezenas marcadas`}</h2>
      <div class="grid25">${seq(1, 25).map((n) => html`<button key=${n} type="button" class="ball ${mine.includes(n) ? 'hit' : ''}" aria-pressed=${String(mine.includes(n))} onClick=${() => toggle(n)}>${two(n)}</button>`)}</div>
      <button type="button" class="btn soft" disabled=${!mine.length} onClick=${() => setMine([])}>Limpar</button>
    </div>
    <div class="stack" style="flex: 1.7 1 380px" aria-live="polite">
      ${!full ? html`<p class="muted">Toque nas dezenas do seu cartão. A leitura aparece com ${lottery.minSize} ou mais, até ${MAX_SIZE}.</p>` : html`<${Failure}>${error}<//>${data && html`
        <div class="row" style="gap: 20px 48px"><${Big} value=${lottery.chance(data.chance)}>${lottery.chanceText}<//>${Object.entries(data.past_hits).map(([hits, count]) => html`<${Big} key=${hits} value=${count}>vezes com ${hits}<//>`)}</div>
        <p class="muted small">Contando os ${data.contests} ${lottery.noun}s já realizados.</p>
        <h2>${insideText(data.checks)}</h2><${Checks} checks=${data.checks} />`}`}
    </div>
  </section>`;
}

export const QUERIES = [
  { path: 'consultas/concurso', name: 'Concurso', about: 'As dezenas e a leitura de qualquer sorteio', view: Contest },
  { path: 'consultas/ultimos', name: 'Últimos concursos', about: 'Lista com soma, pares, repetidas e mais', view: Recent },
  { path: 'consultas/dezenas', name: 'Dezenas', about: 'Mais sorteadas e mais atrasadas', view: NumbersPage },
  { path: 'consultas/ciclo', name: 'Movimentação e ciclo', about: 'O mapa dos sorteios e as que faltam no ciclo', view: Moves },
  { path: 'consultas/padroes', name: 'Padrões', about: 'Quantas vezes cada valor já saiu', view: Patterns },
  { path: 'consultas/cartao', name: 'Analisar cartão', about: 'Marque um cartão e veja a leitura dele', view: CardPage },
];

export function Consultas({ route, lottery = CAIXA }) {
  const name = (query) => query.name.replace('Concurso', title(lottery)).replace('concurso', lottery.noun);
  const page = QUERIES.find((query) => query.path === `consultas/${route[0]}`) ?? QUERIES[0];
  return html`<div class="page">
    <h1>Consultas${lottery === TURBO ? ' da Lotofácil Turbo' : ''}</h1>
    <${Tabs} label="Consultas" options=${QUERIES.map((query) => [lottery.base + query.path, name(query)])} value=${lottery.base + page.path} />
    <${page.view} key=${page.path} lottery=${lottery} />
  </div>`;
}
