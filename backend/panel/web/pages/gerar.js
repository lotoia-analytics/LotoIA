import { html, useState } from '../vendor/htm-preact.js';
import { api, betPath, cards, lotText, money, pct, seq, useAction, useApi } from '../core.js';
import { Chips, Failure, Load, Numbers, Select } from '../ui.js';

const STEP = 5;

function Form({ options, onCreated }) {
  const [typed, setTyped] = useState('20');
  const [size, setSize] = useState(15);
  const [target, setTarget] = useState('');
  const making = useAction();
  const limit = (n) => Math.min(options.max_cards, Math.max(1, Math.trunc(n) || 1));
  const quantity = limit(Number(typed));
  const move = (step) => setTyped(String(limit(quantity === 1 && step > 0 ? step : quantity + step)));
  const contests = [['', `${options.target} (o próximo)`], ...seq(options.first_target, options.last_target).reverse().filter((n) => n !== options.target).map((n) => [n, String(n)])];
  const { chance, price } = options.sizes.find((row) => row.size === size);
  const create = () => making.run(async () => onCreated(await api('lots', { quantity, size, target: target ? Number(target) : null })));
  return html`<section class="box stack" style="flex: 1 1 290px">
    <h2><label for="quantity">Quantos cartões</label></h2>
    <div style="display: flex; align-items: center; gap: 10px">
      <button type="button" class="btn soft" aria-label="Menos cartões" onClick=${() => move(-STEP)}>−</button>
      <input id="quantity" class="field" style="max-width: 96px; text-align: center; font-size: 24px; font-weight: 700" type="number" inputmode="numeric" min="1" max=${options.max_cards} value=${typed} onInput=${(event) => setTyped(event.target.value)} onBlur=${() => setTyped(String(quantity))} />
      <button type="button" class="btn soft" aria-label="Mais cartões" onClick=${() => move(STEP)}>+</button>
    </div>
    <h2>Dezenas por cartão</h2>
    <${Chips} label="Dezenas por cartão" options=${options.sizes.map((row) => [row.size, String(row.size)])} value=${size} onPick=${setSize} />
    <${Select} id="target" label="Concurso" options=${contests} value=${target} onPick=${setTarget} />
    <p class="muted">Chance de cada cartão fazer 11 ou mais: <strong style="color: var(--ink)">${pct(chance)}</strong>.</p>
    ${price === null
      ? html`<p class="note bad">A Caixa aceita até 20 dezenas por cartão. Este tamanho não tem valor de aposta.</p>`
      : html`<div class="stack tight" aria-live="polite">
        <div class="head"><span class="muted">Valor por cartão</span><strong>${money(price)}</strong></div>
        <div class="head"><span class="muted">Total de ${cards(quantity)}</span><strong style="font-size: 24px">${money(price * quantity)}</strong></div>
      </div>`}
    <${Failure}>${making.error}<//>
    <button type="button" class="btn" disabled=${making.busy || !options.enabled} onClick=${create}>${making.busy ? 'Gerando…' : `Gerar ${cards(quantity)}`}</button>
    ${!options.enabled && html`<p class="note bad">A geração está desligada no servidor.</p>`}
  </section>`;
}

const Created = ({ lot }) => html`<section class="box stack" style="flex: 2.2 1 420px" aria-live="polite">
  ${lot ? html`
    <h2>${lotText(lot)}</h2>
    <p class="muted">Gravado no Histórico, para o concurso ${lot.contest}.${lot.repeated_removed > 0 ? ` ${cards(lot.repeated_removed)} de fora, por já terem sido gerados antes.` : ''}</p>
    ${lot.card_cost !== null && html`<p>Valor do lote: <strong>${money(lot.card_cost * lot.cards)}</strong> <span class="muted">(${cards(lot.cards)} de ${money(lot.card_cost)})</span></p>`}
    ${lot.ready && html`<div><a class="chip on" href="#/conferir">Esse concurso já saiu: conferir</a></div>`}
    ${lot.can_bet && html`<div><a class="btn" href=${betPath(lot.id)}>Apostar</a></div>`}
    <div class="stack" style="gap: 10px">${lot.all_cards.map((card, i) => html`<div key=${i} class="card-line"><strong style="width: 32px">${i + 1}</strong><${Numbers} numbers=${card} /></div>`)}</div>`
    : html`<h2>Seus cartões aparecem aqui</h2><p class="muted">Escolha a quantidade e o tamanho, depois aperte Gerar.</p>`}
</section>`;

const Memory = ({ memory }) => html`<details class="box">
  <summary style="cursor: pointer; font-weight: 700">Padrões que os cartões seguem</summary>
  <div class="stack" style="margin-top: 16px">
    <p class="muted">Lidos em ${memory.draws} concursos, do ${memory.first} ao ${memory.last}. Os cartões saem dentro dessas faixas e espalhados entre si. Isso não prevê o sorteio.</p>
    <div class="scroll"><table style="min-width: 620px">
      <thead><tr><th scope="col">Padrão</th><th scope="col">Faixa normal</th><th scope="col">Média dos sorteios</th><th scope="col">Ao acaso</th><th scope="col">Sorteios na faixa</th></tr></thead>
      <tbody>${memory.patterns.map((row) => html`<tr key=${row.label}><th scope="row" style="font-weight: 600">${row.label}</th><td>${row.low} a ${row.high}</td><td>${row.observed_mean.toFixed(1).replace('.', ',')}</td><td>${row.chance_mean.toFixed(1).replace('.', ',')}</td><td>${pct(row.observed_share)}</td></tr>`)}</tbody>
    </table></div>
  </div>
</details>`;

export function Gerar() {
  const options = useApi('generation');
  const [lot, setLot] = useState(null);
  return html`<div class="page"><h1>Gerar jogos</h1><${Load} from=${options}>${(data) => html`
    <div class="row"><${Form} options=${data} onCreated=${setLot} /><${Created} lot=${lot} /></div>
    <${Memory} memory=${data.memory} />
  `}<//></div>`;
}
