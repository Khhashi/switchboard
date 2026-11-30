import { SessionProvider } from "@/components/session";
import { Sidebar } from "@/components/sidebar";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <SessionProvider>
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:shadow">
        Skip to content
      </a>
      <Sidebar />
      <main id="main" className="min-w-0 flex-1 px-4 pt-7 pb-24 sm:px-8 md:pb-12 lg:px-12">
        <div className="mx-auto max-w-[1080px]">{children}</div>
      </main>
    </div>
    </SessionProvider>
  );
}
