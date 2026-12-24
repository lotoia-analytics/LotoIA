import Image from "next/image";
import Link from "next/link";

export function Logo() {
  return (
    <Link href="/" className="inline-flex items-center" aria-label="LotoIA, início">
      <Image
        src="/lotoia-logo.png"
        alt="LotoIA"
        width={600}
        height={213}
        sizes="141px"
        priority
        className="h-[42px] w-auto md:h-[50px]"
      />
    </Link>
  );
}

/** Versão para fundo escuro: o logo oficial tem "Loto" em azul-noite e sumiria. */
export function LogoOnDark() {
  return (
    <span className="inline-flex items-center gap-3 font-logo text-3xl font-extrabold leading-none tracking-tight text-white">
      <Image src="/lotoia-nuvem.png" alt="" width={57} height={50} className="h-[50px] w-auto" />
      <span>
        Loto<span className="text-violeta">IA</span>
      </span>
    </span>
  );
}
