import { html, useState } from '../vendor/htm-preact.js';
import { dec, go, lotText, plural, seq, two, useApi } from '../core.js';
import { Bar, Bars, Big, Chips, Load, Select, Tabs } from '../ui.js';

const Report = ({ report }) => {
  const top = Math.max(1, ...Object.values(report.counts));
  return html`
    <section class="box row" style="gap: 20px 48px">
      ${report.lots && html`<${Big} value=${report.lots}>${report.lots === 1 ? 'lote' : 'lotes'}<//>`}
      <${Big} value=${report.cards}>${report.cards === 1 ? 'cartão' : 'cartões'}<//>
      <${Big} value=${report.inside_all}>dentro de todos os padrões<//>
      <${Big} value=${report.mean_overlap === null ? '–' : dec(report.mean_overlap)}>dezenas em comum entre cartões; ao acaso, ${dec(report.chance_overlap)}<//>
      <${Big} value=${report.repeated}>${report.repeated === 1 ? 'cartão repetido' : 'cartões repetidos'}<//>
    </section>
    <div class="row">
      <section class="box stack" style="flex: 1.2 1 400px"><h2>Em quantos cartões cada dezena aparece</h2>
        <div class="grid25" style="max-width: none; font-size: 16px">${seq(1, 25).map((n) => html`<div key=${n} class="tile" style="padding: 10px 8px; text-align: center"><p style="font-weight: 700">${two(n)}</p><p class="muted small">${report.counts[n] ?? 0}</p><${Bar} thin share=${(report.counts[n] ?? 0) / top} /></div>`)}</div>
      </section>
      <section class="box stack" style="flex: 1 1 360px"><h2>Cartões dentro de cada padrão</h2>
        <${Bars} width=${190} rows=${report.patterns.map((row) => ({ label: row.label, share: row.inside / report.cards, text: `${row.inside} de ${report.cards}` }))} />
      </section>
    </div>`;
};

// `base` é '' na Lotofácil e 'turbo/' na Lotofácil Turbo, no endereço da tela e no da API.
const OneLot = ({ base, lots, picked }) => {
  const lot = lots.find((row) => String(row.id) === picked) ?? lots[0];
  const report = useApi(`${base}coverage/lot/${lot.id}`);
  return html`<div style="max-width: 440px"><${Select} id="covlot" label="Lote" options=${lots.map((row) => [row.id, lotText(row)])} value=${lot.id} onPick=${(id) => go(`${base}cobertura`, id)} /></div>
    <${Load} from=${report}>${(data) => html`<${Report} report=${data} />`}<//>`;
};

function BySize({ base, lots }) {
  const groups = [...new Map(lots.map((lot) => [`${lot.size}?spread=${lot.spread}`, lot])).entries()].sort(([, a], [, b]) => b.spread - a.spread || a.size - b.size);
  const [picked, setPicked] = useState(groups[0][0]);
  const report = useApi(`${base}coverage/size/${picked}`);
  return html`<div class="stack tight"><p class="muted">Tamanho do cartão</p><${Chips} label="Tamanho do cartão" options=${groups.map(([key, lot]) => [key, `${plural(lot.size, 'dezena', 'dezenas')}${lot.spread ? '' : ', gerador anterior'}`])} value=${picked} onPick=${setPicked} /></div>
    <${Load} from=${report}>${(data) => html`<${Report} report=${data} />`}<//>`;
}

export function Cobertura({ route, base = '' }) {
  const lots = useApi(`${base}lots`);
  const bySize = route[0] === 'tamanho';
  return html`<div class="page">
    <h1>Cobertura${base ? ' da Lotofácil Turbo' : ''}</h1>
    <${Tabs} label="O que olhar" options=${[[`${base}cobertura`, 'Um lote'], [`${base}cobertura/tamanho`, 'Todos, por tamanho']]} value=${`${base}cobertura${bySize ? '/tamanho' : ''}`} />
    <${Load} from=${lots}>${(all) => !all.length ? html`<p class="muted">Gere um lote para ver a cobertura.</p>` : bySize ? html`<${BySize} base=${base} lots=${all} />` : html`<${OneLot} base=${base} lots=${all} picked=${route[0]} />`}<//>
  </div>`;
}
