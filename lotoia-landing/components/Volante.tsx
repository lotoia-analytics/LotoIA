"use client";

import { useState } from "react";

import { EXAMPLE_GAMES, formatNumber, formatNumbers } from "@/lib/example";

const ALL_NUMBERS = Array.from({ length: 25 }, (_, index) => index + 1);

export function Volante() {
  const [selected, setSelected] = useState(0);
  const [touched, setTouched] = useState(false);
  const game = EXAMPLE_GAMES[selected];

  function selectGame(index: number) {
    setSelected(index);
    setTouched(true);
  }

  return (
    <div className="mx-auto w-full max-w-[460px] lg:max-w-none">
      <ol
        className="grid grid-cols-5 gap-[clamp(8px,1.1vw,14px)]"
        aria-label="Volante com as 15 dezenas do jogo escolhido"
      >
        {ALL_NUMBERS.map((number) => {
          const position = game.indexOf(number);
          const marked = position >= 0;
          return (
            <li
              key={number}
              style={marked ? { animationDelay: `${position * 70}ms` } : undefined}
              className={`grid aspect-square place-items-center rounded-full border-2 font-display text-[clamp(21px,2.5vw,33px)] font-extrabold leading-none tabular-nums transition-colors duration-200 ${
                marked ? "border-white bg-white text-azul" : "border-white/40"
              } ${marked && !touched ? "animate-marcar" : ""}`}
            >
              {formatNumber(number)}
            </li>
          );
        })}
      </ol>
      <div className="mt-[22px] grid grid-cols-5 gap-2" role="group" aria-label="Ver outro jogo de exemplo">
        {EXAMPLE_GAMES.map((_, index) => (
          <button
            key={index}
            type="button"
            aria-label={`Jogo ${index + 1}`}
            aria-pressed={index === selected}
            onClick={() => selectGame(index)}
            className={`min-h-[46px] rounded-full px-1 font-semibold transition-colors ${
              index === selected ? "bg-violeta text-noite" : "bg-azul-escuro hover:bg-[#0f1c9c]"
            }`}
          >
            <span className="hidden sm:inline">Jogo </span>
            {index + 1}
          </button>
        ))}
      </div>
      <p className="mt-3.5 text-center text-[15px]" aria-live="polite">
        {touched
          ? `Jogo ${selected + 1} de exemplo: ${formatNumbers(game)}`
          : "Jogos de exemplo. Toque para ver cada um no volante."}
      </p>
    </div>
  );
}
