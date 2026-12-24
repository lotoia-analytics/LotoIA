import { html, useEffect, useState } from '../vendor/htm-preact.js';
import { api, cards, go, plural, useAction, useApi } from '../core.js';
import { Failure, Load, LotResult, Numbers } from '../ui.js';

// Endereço que já confere o lote ao abrir: #/conferir/lote/12
export const CHECK_ACTION = 'lote';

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
    setResults(await Promise.all(found.checked.map((id) => api(`lots/${id}`))));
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
      <p class="muted">A conferência é automática: cada lote é comparado só com o concurso dele, quando o resultado sai.</p>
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

export function Conferir({ route }) {
  return html`<div class="page">
    <h1>Conferir resultados</h1>
    <${Official} requested=${route[0] === CHECK_ACTION ? route[1] : null} />
  </div>`;
}
