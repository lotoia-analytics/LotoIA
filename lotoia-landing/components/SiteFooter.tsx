import Link from "next/link";

import { LogoOnDark } from "@/components/Logo";
import {
  COMPANY,
  formatCompanyAddress,
  OFFICIAL_LANDING_HOST,
  supportWhatsappUrl,
} from "@/lib/company";

const LEGAL_LINKS = [
  { href: "/contato", label: "Contato" },
  { href: "/entrega", label: "Entrega" },
  { href: "/reembolso", label: "Reembolso" },
  { href: "/termos", label: "Termos" },
  { href: "/privacidade", label: "Privacidade" },
] as const;

export function SiteFooter() {
  return (
    <footer className="bg-noite py-14 text-[#c6caea]">
      <div className="container-site space-y-9 text-base leading-relaxed">
        <div className="grid gap-9 md:grid-cols-2 lg:grid-cols-[1.4fr_1.2fr_0.8fr] lg:gap-14">
          <div className="space-y-3">
            <LogoOnDark />
            <p>
              {COMPANY.legalName} — plataforma de análise estatística para Lotofácil. Resultados
              passados não garantem resultados futuros. Jogue com responsabilidade.
            </p>
            {COMPANY.cnpj ? <p className="text-[15px]">CNPJ: {COMPANY.cnpj}</p> : null}
          </div>

          <div className="space-y-2">
            <h2 className="font-display text-lg font-extrabold text-white">Contato</h2>
            <p>{formatCompanyAddress()}</p>
            <p>
              E-mail:{" "}
              <a href={`mailto:${COMPANY.email}`} className="underline hover:text-white">
                {COMPANY.email}
              </a>
            </p>
            <p>
              WhatsApp:{" "}
              <a
                href={supportWhatsappUrl()}
                target="_blank"
                rel="noopener noreferrer"
                className="underline hover:text-white"
              >
                {COMPANY.supportWhatsappDisplay}
              </a>
            </p>
            <p className="text-[15px]">Site: {OFFICIAL_LANDING_HOST}</p>
          </div>

          <div className="space-y-2">
            <h2 className="font-display text-lg font-extrabold text-white">
              Informações legais
            </h2>
            <nav className="flex flex-col gap-1">
              {LEGAL_LINKS.map((link) => (
                <Link key={link.href} href={link.href} className="underline hover:text-white">
                  {link.label}
                </Link>
              ))}
            </nav>
          </div>
        </div>

        <p className="text-[15px]">
          © {new Date().getFullYear()} {COMPANY.tradeName}. Todos os direitos reservados.
        </p>
      </div>
    </footer>
  );
}
