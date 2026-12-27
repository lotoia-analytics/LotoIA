import { html, useEffect, useRef, useState } from '../vendor/htm-preact.js';
import { api, downloadCsv, money, oneIn, parseNumbers, pct, plural, seq, two, useApi } from '../core.js';
import { Bar, Big, Board, Checks, Chips, cycleNote, cycleText, Failure, insideCount, insideText, Load, Select, Tabs } from '../ui.js';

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
      <${Board} numbers=${data.numbers} groups=${data.board} />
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

const CycleLengths = ({ lottery, rows }) => rows.length > 0 && html`
  <div class="head"><h2>Quanto os ciclos duraram</h2><${Csv} onClick=${() => downloadCsv(`${lottery.file}-ciclos`, ['Duração', 'Vezes', '% dos ciclos', '% ao acaso', 'Último'], rows.map((r) => [r.length, r.count, pct(r.share), pct(r.chance), r.last_contest]))} /></div>
  <div class="scroll"><table style="min-width: 480px; max-width: 760px">
    <thead><tr><th scope="col">Duração</th><th scope="col">Vezes</th><th scope="col">Dos ciclos</th><th scope="col">Ao acaso</th><th scope="col">Último</th></tr></thead>
    <tbody>${rows.map((row) => html`<tr key=${row.length}><th scope="row">${plural(row.length, lottery.noun, `${lottery.noun}s`)}</th><td>${row.count}</td><td><strong>${pct(row.share)}</strong></td><td>${pct(row.chance)}</td><td>${row.last_contest}</td></tr>`)}</tbody>
  </table></div>`;

function Moves({ lottery }) {
  const [window, setWindow] = useState(20);
  const view = useApi(`${lottery.api}moves?window=${window}`);
  return html`<section class="box stack"><${Load} from=${view}>${(data) => html`
    <div class="stack tight"><h2>${cycleText(data.cycle, lottery.noun)}</h2><p class="muted">${cycleNote(data.cycle, lottery.noun)}</p></div>
    <${Windows} lottery=${lottery} options=${LAST_WINDOWS} value=${window} onPick=${setWindow} />
    <div class="scroll"><table class="moves" style="min-width: 800px"><tbody>${data.draws.map((draw) => html`<tr key=${draw.contest} class=${draw.closed ? 'closed' : ''}><th scope="row">${draw.contest}</th>${seq(1, 25).map((n) => html`<td key=${n}><span class=${draw.numbers.includes(n) ? 'hit' : ''}>${draw.numbers.includes(n) ? two(n) : ''}</span></td>`)}</tr>`)}</tbody>
      <tfoot>${[['Vezes', 'count'], ['Atraso', 'delay'], ['Maior atraso', 'longest_delay'], ['Mais seguidas', 'longest_streak']].map(([name, key]) => html`<tr key=${key} class="muted"><th scope="row" style="font-weight: 500">${name}</th>${data.numbers.slice().sort(ORDERS.number[1]).map((row) => html`<td key=${row.number}>${row[key]}</td>`)}</tr>`)}</tfoot>
    </table></div>
    <p class="muted small">A linha marca o ${lottery.noun} em que um ciclo fechou.</p>
    <${CycleLengths} lottery=${lottery} rows=${data.lengths} />`}<//></section>`;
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

const lineName = (key) => key.replace('linha_', 'Linha ').replace('coluna_', 'Coluna ');

function Lines({ lottery }) {
  const [window, setWindow] = useState(100);
  const view = useApi(`${lottery.api}lines?window=${window}`);
  return html`<section class="box stack"><${Windows} lottery=${lottery} value=${window} onPick=${setWindow} /><${Load} from=${view}>${(data) => {
    const table = (name, rows) => html`<h2>${name}</h2>
      <div class="scroll"><table style="min-width: 640px">
        <thead><tr><th scope="col">Dezenas</th>${seq(0, 5).map((n) => html`<th key=${n} scope="col">Saíram ${n}</th>`)}<th scope="col">No ${data.last}</th></tr></thead>
        <tbody>${rows.map((row) => html`<tr key=${row.key}><th scope="row">${row.numbers.map(two).join(' ')}</th>${row.shares.map((share, n) => html`<td key=${n}>${share === Math.max(...row.shares) ? html`<strong>${pct(share)}</strong>` : pct(share)}</td>`)}<td>${row.last}</td></tr>`)}
          <tr class="muted"><th scope="row" style="font-weight: 500">Ao acaso</th>${data.chances.map((share, n) => html`<td key=${n}>${pct(share)}</td>`)}<td></td></tr></tbody>
      </table></div>`;
    const all = [...data.lines, ...data.columns];
    return html`<div class="head"><p class="muted">Quantas das 5 dezenas saíram, em ${data.window} ${lottery.noun}s.</p><${Csv} onClick=${() => downloadCsv(`${lottery.file}-linhas-e-colunas`, ['Grupo', 'Dezenas', ...seq(0, 5).map((n) => `% com ${n}`), `No ${data.last}`], all.map((r) => [lineName(r.key), r.numbers.map(two).join(' '), ...r.shares.map((s) => pct(s)), r.last]))} /></div>
      ${table('Linhas do volante', data.lines)}${table('Colunas do volante', data.columns)}`;
  }}<//></section>`;
}

const PLACES = ['Mais comum', '2ª mais comum', '3ª mais comum'];

function Positions({ lottery }) {
  const [window, setWindow] = useState(100);
  const view = useApi(`${lottery.api}positions?window=${window}`);
  return html`<section class="box stack"><${Windows} lottery=${lottery} value=${window} onPick=${setWindow} /><${Load} from=${view}>${(data) => html`
    <div class="head"><p class="muted">Com as 15 dezenas em ordem crescente, em ${data.window} ${lottery.noun}s.</p><${Csv} onClick=${() => downloadCsv(`${lottery.file}-posicoes`, ['Posição', ...PLACES.flatMap((name) => [name, '%', '% ao acaso']), 'Menor', 'Maior', `No ${data.last}`], data.rows.map((r) => [r.position, ...PLACES.flatMap((_, i) => (r.top[i] ? [two(r.top[i].number), pct(r.top[i].share), pct(r.top[i].chance)] : ['', '', ''])), two(r.lowest), two(r.highest), two(r.last)]))} /></div>
    <div class="scroll"><table style="min-width: 760px">
      <thead><tr><th scope="col">Posição</th>${PLACES.map((name) => html`<th key=${name} scope="col">${name}</th>`)}<th scope="col">Menor e maior</th><th scope="col">No ${data.last}</th></tr></thead>
      <tbody>${data.rows.map((row) => html`<tr key=${row.position}><th scope="row">${row.position}ª</th>${PLACES.map((name, i) => { const top = row.top[i]; return html`<td key=${name}>${top ? html`<strong>${two(top.number)}</strong> <span class="muted">em ${pct(top.share, 0)}, acaso ${pct(top.chance, 0)}</span>` : '–'}</td>`; })}<td>${two(row.lowest)} a ${two(row.highest)}</td><td>${two(row.last)}</td></tr>`)}</tbody>
    </table></div>`}<//></section>`;
}

const HITS = seq(11, 15);

const CaixaPrices = ({ data }) => html`
  <div class="scroll"><table style="min-width: 940px">
    <thead><tr><th scope="col">Cartão</th><th scope="col">Preço</th><th scope="col">11 ou mais</th><th scope="col">15 acertos</th>${HITS.map((n) => html`<th key=${n} scope="col">Paga com ${n}</th>`)}</tr></thead>
    <tbody>${data.sizes.map((row) => html`<tr key=${row.size}><th scope="row">${row.size} dezenas</th><td><strong>${money(row.price)}</strong></td><td>${pct(row.chance)}</td><td>${oneIn(row.one_in)}</td>${HITS.map((n) => html`<td key=${n}>${row.prizes[n] === null ? '–' : money(row.prizes[n])}</td>`)}</tr>`)}</tbody>
  </table></div>
  ${data.contest && html`<p class="muted small">Prêmios com os valores do concurso ${data.contest}. Os de 14 e 15 acertos mudam a cada concurso.</p>`}
  <p class="muted small">O preço e a chance de 15 acertos crescem juntos: o cartão de 16 custa 16 vezes mais e tem 16 vezes mais chance.</p>`;

const TurboPrices = ({ data }) => html`
  <div class="scroll"><table style="min-width: 520px; max-width: 760px">
    <thead><tr><th scope="col">Cartão</th><th scope="col">Chance de 15</th><th scope="col">Paga por R$ 1</th><th scope="col">Volta em média por R$ 1</th></tr></thead>
    <tbody>${data.sizes.map((row) => html`<tr key=${row.size}><th scope="row">${row.size} dezenas</th><td>${oneIn(row.one_in)}</td><td><strong>${money(row.prize)}</strong></td><td>${money(row.prize / row.one_in)}</td></tr>`)}</tbody>
  </table></div>
  <p class="muted small">Só 15 acertos dá prêmio. Valores da tabela do site em 25/12/2026.</p>`;

function Prices({ lottery }) {
  const view = useApi(`${lottery.api}prices`);
  return html`<section class="box stack"><h2>Quanto custa e quanto paga cada cartão</h2><${Load} from=${view}>${(data) => (lottery === TURBO ? html`<${TurboPrices} data=${data} />` : html`<${CaixaPrices} data=${data} />`)}<//></section>`;
}

const MAX_SIZE = 23;

function Paste({ onCard }) {
  const [text, setText] = useState('');
  const [error, setError] = useState(null);
  const mark = (pasted) => {
    try {
      const numbers = parseNumbers(pasted);
      if (numbers.length > MAX_SIZE) throw new Error(`O cartão vai até ${MAX_SIZE} dezenas. Você colou ${numbers.length}.`);
      onCard(numbers);
      setText('');
      setError(null);
    } catch (problem) {
      setText(pasted);
      setError(problem.message);
    }
  };
  return html`<form class="stack tight" onSubmit=${(event) => { event.preventDefault(); mark(text); }}>
    <label for="paste">Colar jogo</label>
    <div style="display: flex; gap: 10px">
      <input id="paste" class="field" autocomplete="off" placeholder="01 02 05 08…" value=${text} onInput=${(event) => setText(event.target.value)} onPaste=${(event) => { event.preventDefault(); mark(event.clipboardData.getData('text')); }} />
      <button type="submit" class="btn soft" style="flex: none" disabled=${!text.trim()}>Marcar</button>
    </div>
    <${Failure}>${error}<//>
  </form>`;
}

function CardPage({ lottery }) {
  const [mine, setMine] = useState([]);
  const [reading, setReading] = useState({ data: null, error: null });
  const board = useApi(`${lottery.api}board`);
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
      <${Paste} onCard=${setMine} />
      <${Board} numbers=${mine} groups=${board.data ?? []} onToggle=${toggle} />
      <${Failure}>${board.error}<//>
      <button type="button" class="btn soft" disabled=${!mine.length} onClick=${() => setMine([])}>Limpar</button>
    </div>
    <div class="stack" style="flex: 1.7 1 380px" aria-live="polite">
      ${!full ? html`<p class="muted">Cole seu jogo ou toque nas dezenas. A leitura aparece com ${lottery.minSize} ou mais, até ${MAX_SIZE}.</p>` : html`<${Failure}>${error}<//>${data && html`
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
  { path: 'consultas/linhas', name: 'Linhas e colunas', about: 'Quantas dezenas saem em cada parte do volante', view: Lines },
  { path: 'consultas/posicoes', name: 'Dezenas por posição', about: 'Da menor à maior, quais saem mais em cada lugar', view: Positions },
  { path: 'consultas/precos', name: 'Prêmios e custos', about: 'Preço, chance e prêmio por tamanho de cartão', view: Prices },
  { path: 'consultas/cartao', name: 'Analisar cartão', about: 'Cole ou marque um cartão e veja a leitura dele', view: CardPage },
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
