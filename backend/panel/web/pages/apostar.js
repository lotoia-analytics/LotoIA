import { html, useEffect, useRef, useState } from '../vendor/htm-preact.js';
import { api, cards, money, seq, useAction, useApi } from '../core.js';
import { Copy, Failure, Grid25, Load } from '../ui.js';

const warning = ({ contest, open_contest: open }) => {
  if (!open || contest === open) return null;
  return contest < open
    ? `As apostas do concurso ${contest} já fecharam. No app da Caixa, o cartão entraria no ${open}.`
    : `O app da Caixa está no concurso ${open}, e este lote é para o ${contest}. Espere abrir.`;
};

// Próximo cartão sem marca depois do atual, dando a volta no fim.
const nextOpen = (total, done, from) => [...seq(from + 1, total), ...seq(1, from)].find((n) => !done.includes(n));

function Bets({ lot }) {
  const [bets, setBets] = useState(lot);
  const [card, setCard] = useState(() => nextOpen(lot.cards, lot.bet_cards, 0) ?? null);
  const saving = useAction();
  const done = bets.bet_cards;
  const played = done.includes(card);
  const mark = (placed) => saving.run(async () => {
    const saved = await api(`lots/${lot.id}/bets`, { card, placed });
    setBets(saved);
    if (placed) setCard(nextOpen(lot.cards, saved.bet_cards, card) ?? null);
  });
  const move = (step) => setCard((n) => ((n - 1 + step + lot.cards) % lot.cards) + 1);
  const alert = warning(lot);
  // No celular o menu ocupa meia tela: começa já no cartão.
  const top = useRef(null);
  useEffect(() => top.current.scrollIntoView(), []);
  return html`<div class="bet stack" ref=${top}>
    <p class="muted">Lote ${lot.id}, concurso ${lot.contest}. <strong style="color: var(--ink)">${bets.bets} de ${lot.cards} apostados, ${money(bets.spent)}</strong></p>
    ${alert && html`<p class="note bad">${alert}</p>`}
    <section class="box stack" aria-live="polite">
      ${card === null
        ? html`<h2>Tudo apostado</h2><p>${cards(bets.bets)}, ${money(bets.spent)}. Confira se o pagamento foi concluído no app da Caixa.</p><div><a class="btn" href="#/historico/${lot.id}">Voltar ao lote</a></div>`
        : html`<div class="head"><h2>Cartão ${card} de ${lot.cards}</h2><span class=${played ? 'good' : 'muted'} style="font-weight: 600">${played ? 'Já apostado' : money(lot.card_cost)}</span></div>
          <${Grid25} state=${(n) => (lot.all_cards[card - 1].includes(n) ? 'hit' : '')} />
          <${Failure}>${saving.error}<//>
          ${played
            ? html`<button type="button" class="btn soft" disabled=${saving.busy} onClick=${() => mark(false)}>Desmarcar</button>`
            : html`<button type="button" class="btn" disabled=${saving.busy} onClick=${() => mark(true)}>${saving.busy ? 'Salvando…' : 'Já joguei'}</button>`}
          <${Copy} key=${card} cards=${[lot.all_cards[card - 1]]} label="Copiar cartão" />
          ${lot.cards > 1 && html`<div class="turns"><button type="button" class="btn soft" disabled=${saving.busy} onClick=${() => move(-1)}>Anterior</button><button type="button" class="btn soft" disabled=${saving.busy} onClick=${() => move(1)}>Próximo</button></div>`}`}
    </section>
    ${lot.cards > 1 && html`<div class="minis" role="group" aria-label="Cartões do lote">${seq(1, lot.cards).map((n) => html`<button key=${n} type="button" class="mini ${done.includes(n) ? 'done' : ''}" aria-current=${String(n === card)} aria-label="Cartão ${n}${done.includes(n) ? ', apostado' : ''}" disabled=${saving.busy} onClick=${() => setCard(n)}>${done.includes(n) ? '✓' : ''}${n}</button>`)}</div>`}
    ${lot.cards > 1 && html`<div><${Copy} cards=${lot.all_cards} label="Copiar lote" /></div>`}
    <p class="muted small">Marque as dezenas no app da Caixa e pague lá. O painel só anota o que você já jogou.</p>
  </div>`;
}

export function Apostar({ id }) {
  const view = useApi(`lots/${id}`);
  return html`<div class="page">
    <div class="stack tight"><a class="muted" href="#/historico/${id}">Voltar ao lote</a><h1>Apostar</h1></div>
    <${Load} from=${view}>${(lot) => lot.card_cost === null
      ? html`<p class="note bad">A Caixa aceita até 20 dezenas por cartão, e este lote tem ${lot.size}.</p>`
      : lot.can_bet || lot.bets ? html`<${Bets} lot=${lot} />`
      : html`<p class="note bad">Este lote não tem um concurso aberto para apostar.</p>`}<//>
  </div>`;
}
