import { html, useState } from '../vendor/htm-preact.js';
import { pct, plural, two, useApi } from '../core.js';
import { Bar, Chips, Load } from '../ui.js';

const WINDOWS = [20, 50, 100, 300].map((n) => [n, String(n)]);

// A mesma tela para a Lotofácil e a Lotofácil Turbo. `columns` são as colunas antes das dezenas, a primeira com o número do sorteio.
export const DrawResults = ({ noun, window, onPick, numbers, draws, columns }) => html`
  <div class="stack tight"><p class="muted">Quantos ${noun}s olhar</p><${Chips} label=${`Quantos ${noun}s olhar`} options=${WINDOWS} value=${window} onPick=${onPick} /></div>
  <section class="box stack"><h2>Dezenas nos últimos ${draws.length} ${noun}s</h2>
    <div class="tiles">${numbers.map((row) => html`<div key=${row.number} class="tile">
      <p style="display: flex; justify-content: space-between; align-items: baseline"><strong>${two(row.number)}</strong><span style="font-weight: 700">${pct(row.share, 0)}</span></p>
      <${Bar} thin share=${row.share} /><p class="muted small">saiu ${plural(row.count, 'vez', 'vezes')}, atraso ${row.delay}</p></div>`)}</div>
    <p class="muted small">Sair muito ou atrasar não muda a chance no próximo sorteio.</p></section>
  <section class="box stack"><h2>${noun[0].toUpperCase() + noun.slice(1)}s</h2><div class="scroll"><table style="min-width: 620px">
    <thead><tr>${columns.map(([name]) => html`<th key=${name} scope="col">${name}</th>`)}<th scope="col">Dezenas</th></tr></thead>
    <tbody>${draws.map((draw) => html`<tr key=${columns[0][1](draw)}>${columns.map(([name, value], i) => (i ? html`<td key=${name}>${value(draw)}</td>` : html`<th key=${name} scope="row">${value(draw)}</th>`))}<td>${draw.numbers.map(two).join(' ')}</td></tr>`)}</tbody>
  </table></div></section>`;

const COLUMNS = [['Concurso', (draw) => draw.contest], ['Dia', (draw) => draw.date]];

export function Resultados() {
  const [window, setWindow] = useState(50);
  const numbers = useApi(`numbers?window=${window}`);
  const draws = useApi(`contests/recent?window=${window}`);
  return html`<div class="page"><h1>Resultados da Lotofácil</h1><${Load} from=${draws}>${(rows) => html`<${Load} from=${numbers}>${(data) => html`
    <${DrawResults} noun="concurso" window=${window} onPick=${setWindow} numbers=${data.numbers} draws=${rows} columns=${COLUMNS} />`}<//>`}<//></div>`;
}
