import { ArrowRight, Building2, Check, FileClock, KeyRound, ShieldCheck, X } from "lucide-react";
import Link from "next/link";

import { HeroDemo } from "@/components/marketing/hero-demo";
import { Logo } from "@/components/sidebar";

// Replace with your real contact address before publishing.
const CONTACT = "hello@switchboard.example";

// Integrations that exist today (the custom REST API connects any in-house system).
const SYSTEMS = [
  ["GitHub", "--color-cable-red"],
  ["Slack", "--color-cable-yellow"],
  ["Your order system", "--color-cable-blue"],
  ["Any REST API", "--color-cable-grey"],
] as const;

const TRUST = [
  { icon: ShieldCheck, c: "--color-accent", title: "Approval on every write", text: "Nothing changes until a person says yes." },
  { icon: Building2, c: "--color-cable-blue", title: "Your company only", text: "Agents, keys and logs are walled off per organisation." },
  { icon: KeyRound, c: "--color-cable-yellow", title: "Encrypted, then deleted", text: "Keys and logs are encrypted and expire on your schedule." },
  { icon: FileClock, c: "--color-cable-teal", title: "Every step on record", text: "Who asked, what was read, who approved." },
];

function Container({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <div className={`mx-auto w-full max-w-[1120px] px-[max(4vw,20px)] ${className}`}>{children}</div>;
}

function Cta({ className = "" }: { className?: string }) {
  return (
    <a
      href={`mailto:${CONTACT}`}
      className={`group inline-flex h-12 items-center gap-2 rounded-full bg-accent-strong pr-5 pl-6 text-[15px] font-medium text-on-accent shadow-[0_10px_30px_-10px_var(--color-accent)] transition-colors hover:bg-accent-hover ${className}`}
    >
      Book a demo <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" />
    </a>
  );
}

function Step({ n, title, text, children }: { n: string; title: string; text: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col">
      <div className="card-glass relative flex h-[200px] items-center justify-center overflow-hidden rounded-2xl p-6">{children}</div>
      <div className="mt-5 flex gap-3">
        <span className="font-mono text-[13px] text-accent-fg">{n}</span>
        <div>
          <h3 className="text-[17px] font-semibold tracking-[-0.01em]">{title}</h3>
          <p className="mt-1 text-[15px] leading-relaxed text-muted">{text}</p>
        </div>
      </div>
    </div>
  );
}

export default function Home() {
  return (
    <div data-theme="light" className="min-h-screen overflow-x-clip bg-bg text-fg">
      <header className="sticky top-0 z-30 border-b border-line/60 bg-bg/75 backdrop-blur-xl">
        <div aria-hidden className="cable-stripe h-[3px]" />
        <Container className="flex h-16 items-center">
          <Link href="/" aria-label="Switchboard home">
            <Logo />
          </Link>
          <nav aria-label="Main" className="ml-auto flex items-center gap-6 text-[14px]">
            <a href="#how" className="hidden text-muted transition-colors hover:text-fg sm:inline">
              How it works
            </a>
            <a href="#trust" className="hidden text-muted transition-colors hover:text-fg sm:inline">
              Security
            </a>
            <Link href="/app" className="font-medium transition-colors hover:text-accent-fg">
              Sign in
            </Link>
          </nav>
        </Container>
      </header>

      <main>
        {/* Hero: one message, one action, the product itself */}
        <section className="relative pt-[clamp(64px,10vw,128px)] pb-[clamp(56px,7vw,96px)]">
          <div aria-hidden className="bg-grid pointer-events-none absolute inset-x-0 top-0 h-[640px]" />
          <div aria-hidden className="pointer-events-none absolute top-[-280px] left-[38%] h-[560px] w-[760px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,var(--glow),transparent)]" />
          <div aria-hidden className="pointer-events-none absolute top-[-200px] left-[66%] h-[480px] w-[640px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,var(--glow-2),transparent)]" />
          <Container className="relative text-center">
            <h1 className="mx-auto max-w-[14ch] text-[clamp(46px,8vw,88px)] leading-[0.98] font-semibold tracking-[-0.05em] text-balance">
              <span className="text-gradient">AI agents that </span>
              <span className="text-accent-gradient">ask first</span>
            </h1>
            <p className="mx-auto mt-6 max-w-[40ch] text-[clamp(17px,1.7vw,20px)] leading-relaxed text-muted">
              They work in your systems and wait for a yes before they change anything.
            </p>
            <Cta className="mt-9" />
          </Container>
          <Container className="relative mt-[clamp(56px,7vw,88px)]">
            <HeroDemo />
            <p className="mt-4 text-center text-[13px] text-faint">Try it: approve or reject. Nothing real is called.</p>
          </Container>
        </section>

        {/* How it works: three steps, one picture each */}
        <section id="how" className="scroll-mt-16 border-t border-line py-[clamp(80px,10vw,136px)]">
          <Container>
            <h2 className="text-gradient max-w-[18ch] text-[clamp(32px,4.4vw,52px)] leading-[1.04] font-semibold tracking-[-0.035em]">
              Live in an afternoon. Safe from day one.
            </h2>
            <div className="mt-14 grid gap-10 md:grid-cols-3 md:gap-6">
              <Step n="01" title="Connect" text="Add a token for the systems you use. It's encrypted and the AI never sees it.">
                <div className="flex w-full max-w-[230px] flex-col gap-2">
                  {SYSTEMS.map(([name, c], i) => (
                    <div key={name} className="flex items-center gap-2.5 rounded-lg border border-line bg-surface px-3 py-2 text-[13px] shadow-[var(--shadow-card)]">
                      <span className="size-2 rounded-full" style={{ background: `var(${c})` }} />
                      {name}
                      <span className={`ml-auto text-[11.5px] ${i < 3 ? "text-ok" : "text-faint"}`}>{i < 3 ? "Connected" : "+ Add"}</span>
                    </div>
                  ))}
                </div>
              </Step>
              <Step n="02" title="Give it a job" text="Write what it should do in plain words and pick the tools it may use.">
                <div className="w-full max-w-[250px] rounded-xl border border-line bg-surface p-3.5 text-[13px] shadow-[var(--shadow-card)]">
                  <p className="leading-relaxed text-muted">
                    “Answer order questions. Offer a refund if the parcel came back.”
                  </p>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {["orders.get", "tracking", "refund ✎"].map((t) => (
                      <span key={t} className="rounded-md bg-surface-2 px-2 py-0.5 font-mono text-[11.5px]">
                        {t}
                      </span>
                    ))}
                  </div>
                </div>
              </Step>
              <Step n="03" title="Approve what matters" text="Reading runs on its own. Anything that changes data waits for your team.">
                <div className="w-full max-w-[250px] overflow-hidden rounded-xl border border-warn/30 bg-surface shadow-[var(--shadow-pop)]">
                  <div className="bg-warn-dim px-3.5 py-2 text-[12.5px] font-medium text-warn">Refund 1 299 kr?</div>
                  <div className="flex gap-2 p-3">
                    <span className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-md bg-accent-strong text-[12.5px] font-medium text-on-accent">
                      <Check className="size-3.5" /> Approve
                    </span>
                    <span className="inline-flex h-8 flex-1 items-center justify-center gap-1 rounded-md border border-line-strong text-[12.5px]">
                      <X className="size-3.5" /> Reject
                    </span>
                  </div>
                </div>
              </Step>
            </div>
          </Container>
        </section>

        {/* Trust: four promises */}
        <section id="trust" className="scroll-mt-16 border-t border-line py-[clamp(80px,10vw,136px)]">
          <Container>
            <div className="grid gap-12 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] lg:gap-16">
              <div>
                <h2 className="text-gradient text-[clamp(32px,4.4vw,52px)] leading-[1.04] font-semibold tracking-[-0.035em]">Built for your security review.</h2>
                <p className="mt-5 max-w-[38ch] text-[17px] leading-relaxed text-muted">
                  Runs on your servers. The AI model only sees the request and what the agent reads, never your keys.
                </p>
              </div>
              <div className="grid gap-x-8 gap-y-9 sm:grid-cols-2">
                {TRUST.map(({ icon: Icon, c, title, text }) => (
                  <div key={title}>
                    <span className="grid size-10 place-items-center rounded-xl" style={{ color: `var(${c})`, background: `color-mix(in srgb, var(${c}) 12%, transparent)` }}>
                      <Icon className="size-5" />
                    </span>
                    <h3 className="mt-4 text-[16px] font-semibold">{title}</h3>
                    <p className="mt-1 text-[15px] leading-relaxed text-muted">{text}</p>
                  </div>
                ))}
              </div>
            </div>
          </Container>
        </section>

        {/* Close */}
        <section className="pb-[clamp(56px,7vw,96px)]">
          <Container>
            <div data-theme="dark" className="relative overflow-hidden rounded-[28px] bg-bg px-6 py-[clamp(72px,9vw,120px)] text-center">
              <div aria-hidden className="cable-stripe absolute inset-x-0 top-0 h-1" />
              <div aria-hidden className="bg-grid pointer-events-none absolute inset-0 [mask-image:radial-gradient(ellipse_60%_70%_at_50%_100%,black,transparent)]" />
              <div aria-hidden className="pointer-events-none absolute bottom-[-340px] left-1/2 h-[600px] w-[900px] -translate-x-1/2 rounded-full bg-[radial-gradient(closest-side,var(--glow),transparent)]" />
              <div className="relative">
                <h2 className="text-gradient mx-auto max-w-[16ch] text-[clamp(34px,5.4vw,60px)] leading-[1.02] font-semibold tracking-[-0.04em]">
                  Start with one task your team repeats.
                </h2>
                <Cta className="mt-9" />
                <p className="mt-5 text-[13.5px] text-faint">{CONTACT}</p>
              </div>
            </div>
          </Container>
        </section>
      </main>

      <footer className="py-8">
        <Container className="flex flex-wrap items-center gap-x-6 gap-y-3 text-[13.5px] text-muted">
          <Logo />
          <span className="text-faint">© {new Date().getFullYear()}</span>
          <a href={`mailto:${CONTACT}`} className="ml-auto hover:text-fg">
            Contact
          </a>
          <Link href="/app" className="hover:text-fg">
            Sign in
          </Link>
        </Container>
      </footer>
    </div>
  );
}
