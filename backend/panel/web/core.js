// Pedidos à API, endereço da página e formatos usados em todo o painel.
import { useCallback, useEffect, useRef, useState } from './vendor/htm-preact.js';

export const two = (n) => String(n).padStart(2, '0');
export const dec = (value, places = 1) => value.toFixed(places).replace('.', ',');
export const pct = (share, places = 1) => `${dec(100 * share, places)}%`;
export const money = (value) => (value === null || value === undefined ? 'a divulgar' : value.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' }));
// Chance pequena, no formato "1 em 4.006".
export const oneIn = (n) => `1 em ${n < 100 ? dec(n) : Math.round(n).toLocaleString('pt-BR')}`;
export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;
export const cards = (n) => plural(n, 'cartão', 'cartões');
export const lotText = (lot) => `Lote ${lot.id}: ${cards(lot.cards)} de ${lot.size} dezenas`;
export const betPath = (id) => `#/historico/${id}/apostar`;
export const seq = (from, to) => Array.from({ length: to - from + 1 }, (_, i) => from + i);
export const day = (iso) => new Date(iso).toLocaleDateString('pt-BR', { timeZone: 'America/Sao_Paulo' });

// A primeira resposta diz a versão desta aba. Outra versão depois dela: houve publicação.
let version = null;
let stale = false;
let onStale = () => {};
export const whenStale = (action) => { onStale = action; };
export const isStale = () => stale;
function readVersion(response) {
  const current = response.headers.get('X-Panel-Version');
  if (!current || current === version) return;
  if (version !== null && !stale) {
    stale = true;
    onStale();
  }
  version ??= current;
}

let onSignedOut = () => {};
export const whenSignedOut = (action) => { onSignedOut = action; };

export async function api(path, body) {
  const options = body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) };
  let response;
  try {
    response = await fetch(`/api/${path}`, options);
  } catch {
    throw new Error('Sem conexão com o painel. Tente de novo.');
  }
  readVersion(response);
  const data = await response.json().catch(() => null);
  if (response.ok) return data;
  if (response.status === 401 && path !== 'login') onSignedOut();
  throw new Error(typeof data?.detail === 'string' ? data.detail : 'O painel não conseguiu responder. Tente de novo.');
}

// Lê um endereço da API. Troca de endereço mantém a leitura anterior até a nova chegar.
export function useApi(path) {
  const [state, setState] = useState({ path: null, data: null, error: null });
  const [round, setRound] = useState(0);
  useEffect(() => {
    if (!path) return undefined;
    let current = true;
    api(path).then(
      (data) => current && setState({ path, data, error: null }),
      (error) => current && setState({ path, data: null, error: error.message }),
    );
    return () => { current = false; };
  }, [path, round]);
  return { ...state, loading: Boolean(path) && state.path !== path, reload: useCallback(() => setRound((n) => n + 1), []) };
}

// Lê as dezenas coladas, separadas por qualquer coisa ou grudadas: "010203".
export function parseNumbers(text) {
  const numbers = (text.match(/\d+/g) ?? []).flatMap((run) => (run.length > 2 && run.length % 2 === 0 ? run.match(/../g) : [run])).map(Number);
  if (!numbers.length) throw new Error('Nenhuma dezena no texto colado.');
  const outside = numbers.filter((n) => n < 1 || n > 25);
  if (outside.length) throw new Error(`As dezenas vão de 01 a 25. Confira: ${outside.join(', ')}.`);
  const repeated = numbers.filter((n, i) => numbers.indexOf(n) !== i);
  if (repeated.length) throw new Error(`Dezena repetida: ${[...new Set(repeated)].map(two).join(', ')}. Cole um cartão por vez.`);
  return numbers.sort((a, b) => a - b);
}

// Uma ação por vez: enquanto uma roda, o botão fica travado.
export function useAction() {
  const [state, setState] = useState({ busy: false, error: null });
  const running = useRef(false);
  const run = useCallback(async (action) => {
    if (running.current) return;
    running.current = true;
    setState({ busy: true, error: null });
    try {
      await action();
      setState({ busy: false, error: null });
    } catch (error) {
      setState({ busy: false, error: error.message });
    } finally {
      running.current = false;
    }
  }, []);
  return { ...state, run };
}

const readRoute = () => location.hash.replace(/^#\/?/, '').split('/').filter(Boolean);
export const go = (...parts) => { location.hash = `/${parts.join('/')}`; };
export function useRoute() {
  const [route, setRoute] = useState(readRoute);
  useEffect(() => {
    const update = () => {
      if (stale) { location.reload(); return; }
      setRoute(readRoute());
      scrollTo(0, 0);
    };
    addEventListener('hashchange', update);
    return () => removeEventListener('hashchange', update);
  }, []);
  return route;
}

// Planilha em CSV no formato do Excel em português.
export function downloadCsv(name, header, rows) {
  const cell = (value) => `"${String(value ?? '').replaceAll('"', '""')}"`;
  const text = [header, ...rows].map((row) => row.map(cell).join(';')).join('\r\n');
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/csv;charset=utf-8' }));
  link.download = `${name}.csv`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
