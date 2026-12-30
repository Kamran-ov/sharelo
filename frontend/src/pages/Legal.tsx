import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { api } from "../api";
import { LegalLinks } from "../components/LegalLinks";
import Logo from "../components/Logo";
import { QueryState } from "../components/ui";
import { privacy, terms, UPDATED, type About, type Section } from "../lib/legal";
import { FRONT_PAGE } from "../lib/demo";

const PAGES = {
  privacy: { title: "Privacy", sections: privacy },
  terms: { title: "Terms", sections: terms },
};

function Part({ section }: { section: Section }) {
  return (
    <section className="space-y-2">
      <h2 className="font-heading text-lg font-semibold">{section.title}</h2>
      {section.list && (
        <ul className="list-disc space-y-1.5 pl-5">
          {section.list.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      )}
      {section.text?.map((line) => (
        <p key={line}>{line}</p>
      ))}
    </section>
  );
}

/** /privacy and /terms (084), for everybody. The words are in `lib/legal.ts`. */
export default function Legal({ page }: { page: keyof typeof PAGES }) {
  const { title, sections } = PAGES[page];
  const about = useQuery({ queryKey: ["about"], queryFn: () => api<About>("GET", "/about/") });
  // The same component serves both addresses, so going from one to the other keeps the scroll.
  // `void`: newer browsers answer scrollTo with a promise, which React would call as a clean-up.
  useEffect(() => void window.scrollTo(0, 0), [page]);
  return (
    <main className="mx-auto max-w-2xl space-y-6 break-words px-5 pb-10 pt-6 text-md" data-desktop-screen="legal" data-testid={`legal-${page}`}>
      {/* A page load, not a route: `/` is the landing page, or the app for people who are signed in (085). */}
      <a href={FRONT_PAGE} aria-label="Sharelo" className="inline-block">
        <Logo size={32} wordmark />
      </a>
      <h1 className="font-heading text-xl font-semibold">{title}</h1>
      <QueryState query={about} label="this page">
        {(facts) => (
          <>
            {sections(facts).map((s) => (
              <Part key={s.title} section={s} />
            ))}
          </>
        )}
      </QueryState>
      <footer className="space-y-2 border-t border-line pt-4">
        <p className="text-sm text-muted">Last changed on {UPDATED}.</p>
        <LegalLinks />
      </footer>
    </main>
  );
}
