import { html, useEffect, useState } from '../vendor/htm-preact.js';
import { api, cards, go, lotText, plural, useAction, useApi } from '../core.js';
import { Bars, Big, Chips, Failure, Load, LotResult, Numbers, Select, Tabs } from '../ui.js';

// Endereço que já confere o lote ao abrir: #/conferir/lote/12
export const CHECK_ACTION = 'lote';
const MODES = [['conferir', 'Resultado oficial'], ['conferir/simular', 'Simular em outros concursos']];
const WINDOWS = [10, 20, 30, 50];

function Official({ requested }) {
  const lots = useApi('lots');
  const latest = useApi('contests/latest');
  const checking = useAction();
  const [results, setResults] = useState([]);
  const [message, setMessage] = useState(null);
  const [syncing, setSyncing] = useState(false);

  const check = (ids) => checking.run(async () => {
    setResults([]);
    setMessage(null);
    try {
      for (const id of ids) {
        const lot = await api(`lots/${id}/check`, {});
        setResults((done) => [...done, lot]);
      }
    } finally {
      lots.reload();
    }
  });
  const sync = () => checking.run(async () => {
    setMessage(null);
    setSyncing(true);
    const found = await api('sync', {}).finally(() => setSyncing(false));
    setMessage(found.new ? `${plural(found.new, 'concurso novo', 'concursos novos')}. O último é o ${found.latest}.` : `Nada de novo. O último sorteado é o ${found.latest}.`);
    lots.reload();
    latest.reload();
  });
  useEffect(() => {
    if (!requested) return;
    go('conferir');
    check([requested]);
  }, [requested]);

  return html`
    <section class="box stack">
      <${Load} from=${latest}>${(contest) => html`<div class="head"><h2>Concurso ${contest.contest}, o último sorteado</h2><button type="button" class="btn soft" disabled=${checking.busy} onClick=${sync}>${syncing ? 'Buscando…' : 'Buscar resultado novo'}</button></div>
        <${Numbers} numbers=${contest.numbers} drawn=${contest.numbers} />`}<//>
      ${message && html`<p class="note" role="status">${message}</p>`}
      <${Failure}>${checking.error}<//>
      <${Load} from=${lots}>${(all) => {
        const waiting = all.filter((lot) => lot.situation === 'a_conferir');
        const ready = waiting.filter((lot) => lot.ready);
        if (!waiting.length) return html`<p class="muted">Nenhum lote esperando conferência.</p>`;
        return html`<div class="stack" style="gap: 0">
          ${ready.length > 1 && html`<div style="padding-bottom: 14px"><button type="button" class="btn" disabled=${checking.busy} onClick=${() => check(ready.map((lot) => lot.id))}>Conferir os ${ready.length} lotes prontos</button></div>`}
          ${waiting.map((lot) => html`<div key=${lot.id} class="head" style="padding: 12px 0; border-top: 1px solid var(--line)">
            <div style="flex: 1 1 200px"><p style="font-weight: 700">Lote ${lot.id}</p><p class="muted">${cards(lot.cards)} de ${lot.size} dezenas${lot.contest ? `, concurso ${lot.contest}` : ''}</p></div>
            ${lot.ready
              ? html`<button type="button" class="btn ${ready.length > 1 ? 'soft' : ''}" disabled=${checking.busy} onClick=${() => check([lot.id])}>Conferir</button>`
              : html`<a class="chip" href="#/historico/${lot.id}">Espera o sorteio</a>`}
          </div>`)}
        </div>`;
      }}<//>
    </section>
    <div class="page" aria-live="polite">${results.map((lot) => html`<${LotResult} key=${lot.id} lot=${lot} />`)}</div>`;
}

function Simulation() {
  const lots = useApi('lots');
  const [picked, setPicked] = useState('');
  const [window, setWindow] = useState(20);
  const [range, setRange] = useState(null);
  const lot = picked || lots.data?.[0]?.id;
  const custom = window === 'range';
  const query = custom ? range && `first=${range.first}&last=${range.last}` : `window=${window}`;
  const result = useApi(lot && query ? `lots/${lot}/simulation?${query}` : null);
  const submit = (event) => {
    event.preventDefault();
    const form = new FormData(event.target);
    setRange({ first: Number(form.get('first')), last: Number(form.get('last')) });
  };
  return html`<section class="box"><${Load} from=${lots}>${(all) => !all.length ? html`<p class="muted">Gere um lote para simular.</p>` : html`
    <h2>Como um lote teria ido em outros concursos</h2>
    <div class="row">
      <div style="flex: 1 1 260px"><${Select} id="simlot" label="Lote" options=${all.map((row) => [row.id, lotText(row)])} value=${lot} onPick=${setPicked} /></div>
      <div style="flex: 1 1 320px"><p style="margin-bottom: 6px">Últimos concursos</p><${Chips} label="Concursos" options=${[...WINDOWS.map((n) => [n, String(n)]), ['range', 'Escolher']]} value=${window} onPick=${setWindow} /></div>
    </div>
    ${custom && html`<form class="row" style="gap: 12px; align-items: flex-end" onSubmit=${submit}>
      <div style="flex: 0 1 150px"><label class="lab" for="first">Do concurso</label><input id="first" name="first" class="field" type="number" min="1" required /></div>
      <div style="flex: 0 1 150px"><label class="lab" for="last">Até o concurso</label><input id="last" name="last" class="field" type="number" min="1" required /></div>
      <button class="btn">Simular</button><p class="muted small">Até 50 concursos por vez.</p>
    </form>`}
    ${query && html`<${Load} from=${result}>${(done) => {
      const top = Math.max(1, ...Object.values(done.tiers));
      return html`<div class="row" style="gap: 20px 48px"><${Big} value="${done.contests_with_prize} de ${done.contests}">concursos com prêmio<//><${Big} value=${done.prized_cards}>cartões premiados<//><${Big} value=${done.best ?? '–'}>melhor acerto<//></div>
        <${Bars} rows=${Object.entries(done.tiers).map(([hits, count]) => ({ label: `${hits} acertos`, share: count / top, text: count }))} />
        ${done.rows.length > 0 && html`<details><summary style="cursor: pointer; font-weight: 600">Ver concurso por concurso</summary><div class="scroll"><table>
          <thead><tr><th scope="col">Concurso</th><th scope="col">Cartões premiados</th><th scope="col">Melhor</th></tr></thead>
          <tbody>${done.rows.map((row) => html`<tr key=${row.contest}><th scope="row">${row.contest}</th><td>${row.prized} de ${done.cards}</td><td>${row.best}</td></tr>`)}</tbody>
        </table></div></details>`}`;
    }}<//>`}
    <p class="muted small">Só compara. Não muda a conferência do lote e não prevê o próximo sorteio.</p>
  `}<//></section>`;
}

export function Conferir({ route }) {
  const simulating = route[0] === 'simular';
  return html`<div class="page">
    <h1>Conferir resultados</h1>
    <${Tabs} label="Tipo de conferência" options=${MODES} value=${simulating ? MODES[1][0] : MODES[0][0]} />
    ${simulating ? html`<${Simulation} />` : html`<${Official} requested=${route[0] === CHECK_ACTION ? route[1] : null} />`}
  </div>`;
}
