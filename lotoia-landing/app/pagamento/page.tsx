"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Logo } from "@/components/Logo";
import type { CheckoutResponse } from "@/lib/api";
import { getPlanById } from "@/lib/plans";

export default function PagamentoPage() {
  const [checkout, setCheckout] = useState<CheckoutResponse | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const raw = sessionStorage.getItem("lotoia_checkout");
    if (!raw) {
      return;
    }
    try {
      setCheckout(JSON.parse(raw) as CheckoutResponse);
    } catch {
      setCheckout(null);
    }
  }, []);

  const plan = checkout ? getPlanById(checkout.plano) : undefined;

  async function copyPix() {
    if (!checkout?.pix_copia_cola) {
      return;
    }
    await navigator.clipboard.writeText(checkout.pix_copia_cola);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2500);
  }

  if (!checkout) {
    return (
      <main className="mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-4 py-16">
        <h1 className="font-display text-3xl font-black text-noite">Pagamento não encontrado</h1>
        <p className="mt-3 text-texto">Volte para a landing e inicie uma nova assinatura.</p>
        <Link href="/" className="mt-6 inline-flex text-azul hover:underline">
          Voltar para www.lotoia.chat
        </Link>
      </main>
    );
  }

  return (
    <main className="mx-auto min-h-screen max-w-2xl px-4 py-10 sm:py-16">
      <Logo />
      <Link href="/" className="mt-6 block w-fit text-sm text-azul hover:underline">
        ← Voltar
      </Link>
      <h1 className="font-display mt-6 text-3xl font-black text-noite sm:text-4xl">Pagamento PIX</h1>
      <p className="mt-3 text-texto">
        Plano {plan?.name ?? checkout.plano} · R$ {checkout.valor.toFixed(2).replace(".", ",")} por{" "}
        {plan?.subscriptionDays ?? 30} dias · PIX expira em{" "}
        {checkout.expiracao}
      </p>

      <div className="mt-8 rounded-2xl bg-nevoa p-6">
        <div className="mx-auto flex max-w-[220px] justify-center rounded-xl bg-white p-4">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={checkout.pix_qr_code} alt="QR Code PIX" className="h-auto w-full" />
        </div>

        <p className="mt-6 text-sm text-texto">Copia e cola PIX</p>
        <textarea
          readOnly
          value={checkout.pix_copia_cola}
          className="mt-2 h-28 w-full rounded-xl border-2 border-[#b9b6dd] bg-white p-4 text-xs text-noite"
        />
        <button
          type="button"
          onClick={copyPix}
          className="mt-4 w-full rounded-full bg-azul px-4 py-4 font-bold text-white transition hover:bg-azul-escuro"
        >
          {copied ? "PIX copiado!" : "Copiar código PIX"}
        </button>
      </div>

      <p className="mt-6 text-sm text-texto">
        Após a confirmação do pagamento, seu WhatsApp será ativado automaticamente. Em seguida,
        mande <strong className="text-noite">olá</strong> para o bot LotoIA.
      </p>
    </main>
  );
}
