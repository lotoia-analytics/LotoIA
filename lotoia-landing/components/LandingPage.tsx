"use client";

import { useState } from "react";

import { Faq } from "@/components/Faq";
import { Footer } from "@/components/Footer";
import { Form } from "@/components/Form";
import { Hero } from "@/components/Hero";
import { HowItWorks } from "@/components/HowItWorks";
import { Logo } from "@/components/Logo";
import { Plans } from "@/components/Plans";
import { TrialButton } from "@/components/TrialButton";
import { PLANS } from "@/lib/plans";

const NAV_LINKS = [
  { href: "#como-funciona", label: "Como funciona" },
  { href: "#planos", label: "Plano" },
  { href: "#duvidas", label: "Dúvidas" },
];

export function LandingPage() {
  const [isFormOpen, setIsFormOpen] = useState(false);

  function openForm() {
    setIsFormOpen(true);
  }

  return (
    <div className="text-[17px] leading-[1.55]">
      <header className="container-site flex items-center justify-between gap-3 py-3.5 lg:gap-8">
        <div className="mr-auto">
          <Logo />
        </div>
        <nav className="hidden gap-8 lg:flex" aria-label="Seções da página">
          {NAV_LINKS.map((link) => (
            <a key={link.href} href={link.href} className="py-2.5 font-semibold hover:text-azul">
              {link.label}
            </a>
          ))}
        </nav>
        <TrialButton className="!min-h-[46px] bg-azul !px-[22px] !py-2 text-white hover:bg-azul-escuro">
          Testar grátis
        </TrialButton>
      </header>

      <main>
        <Hero onSubscribe={openForm} />
        <HowItWorks />
        <Plans onSubscribe={openForm} />
        <Faq />
      </main>
      <Footer />

      <Form isOpen={isFormOpen} selectedPlan={PLANS[0].id} onClose={() => setIsFormOpen(false)} />
    </div>
  );
}
