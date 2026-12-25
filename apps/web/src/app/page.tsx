import Link from "next/link";
import { HealthStatus } from "@/components/health-status";

const exampleTab = `e|--0--2--3--|
B|--1--3--0--|
G|--0--2--0--|
D|--2--0--0--|
A|--3--------|
E|-----------|`;

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-12 px-6 py-16">
      <section className="max-w-2xl">
        <p className="text-sm tracking-[0.25em] text-accent">GUITAR TUTORIALS TO TAB</p>
        <h1 className="mt-4 text-4xl font-medium leading-tight text-text sm:text-5xl">
          Keep the instructor&apos;s arrangement, not a generic transcription.
        </h1>
        <p className="mt-5 text-lg leading-8 text-muted">
          NOFRET reads an authorized tutorial recording, extracts what was actually taught,
          and turns it into editable tablature you can review.
        </p>
        <form action="/search" className="mt-8 flex flex-col gap-3 sm:flex-row">
          <input
            name="q"
            placeholder="Search a song, artist, or creator"
            className="h-12 flex-1 rounded-md border border-secondary bg-surface px-4 text-text outline-none placeholder:text-muted"
          />
          <button
            type="submit"
            className="h-12 rounded-md bg-accent px-5 text-sm font-medium text-background"
          >
            Search
          </button>
        </form>
        <div className="mt-4">
          <Link href="/library" className="text-sm text-accent hover:underline">
            Open library
          </Link>
        </div>
      </section>

      <section className="grid gap-6 md:grid-cols-3">
        {[
          ["Speech", "Timestamped transcript and the instructor's stated tuning, capo, and chords."],
          ["Audio", "Detected notes and beats, checked against the music engine."],
          ["Review", "Conflicts stay visible so uncertain measures can be corrected."],
        ].map(([title, body]) => (
          <article key={title} className="rounded-lg border border-secondary bg-surface p-5">
            <h2 className="text-accent">{title}</h2>
            <p className="mt-2 text-sm leading-6 text-muted">{body}</p>
          </article>
        ))}
      </section>

      <section className="grid gap-6 md:grid-cols-2">
        <article className="rounded-lg border border-secondary bg-surface p-5">
          <h2 className="text-accent">Example tab</h2>
          <p className="mt-2 text-sm text-muted">
            A static illustration of the six-string layout. This is not a generated analysis.
          </p>
          <pre className="mt-4 overflow-x-auto font-mono text-sm leading-6 text-text">
            {exampleTab}
          </pre>
        </article>
        <HealthStatus />
      </section>
    </main>
  );
}
