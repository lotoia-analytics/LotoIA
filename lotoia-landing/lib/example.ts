/** Números ilustrativos: servem só para mostrar como o cliente recebe os jogos. */
export const EXAMPLE_GAMES: number[][] = [
  [1, 3, 4, 5, 7, 9, 10, 11, 13, 14, 17, 19, 20, 22, 25],
  [2, 3, 5, 6, 8, 10, 11, 12, 14, 16, 18, 20, 21, 24, 25],
  [1, 2, 4, 6, 7, 9, 12, 13, 15, 16, 18, 19, 22, 23, 24],
  [1, 4, 5, 8, 9, 10, 13, 15, 17, 18, 20, 21, 22, 23, 25],
  [2, 3, 6, 7, 8, 11, 12, 14, 15, 17, 19, 21, 23, 24, 25],
];

export const EXAMPLE_DRAW: number[] = [1, 2, 4, 5, 9, 10, 11, 13, 14, 16, 18, 20, 21, 23, 24];

export function formatNumber(value: number): string {
  return String(value).padStart(2, "0");
}

export function formatNumbers(values: number[]): string {
  return values.map(formatNumber).join(" ");
}

export function countHits(game: number[]): number {
  return game.filter((value) => EXAMPLE_DRAW.includes(value)).length;
}
