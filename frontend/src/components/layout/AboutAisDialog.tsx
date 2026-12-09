"use client";

/* "About AIS": what the project is and why it exists (from the proposal and project plan),
   how its AI similarity check works, the team that built it, its supervisor and who
   proposed it. Claims here match the backend: a local embedding model (all-MiniLM-L6-v2),
   nearest-neighbour search in a vector database, and a score that is the share of
   passages matching earlier work at or above the instructor's threshold. */
import {
  BrainCircuit, Building2, Check, FileText, Gauge, GraduationCap, Info, Lightbulb, Lock, Repeat, Search, Server,
  ShieldCheck, Sparkles, UserCheck,
} from "lucide-react";
import type { ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

const CAPABILITIES = [
  "Catch copying even when it has been paraphrased or reworded, not just pasted.",
  "Score how much of a document matches earlier work, as a percentage.",
  "Highlight each matched passage side by side with its source.",
  "Check coursework of every kind: reports, assignments and homework.",
  "Give students and instructors one web-based place to submit and review.",
];

/* The pipeline a submission goes through, in order. */
const STEPS = [
  { icon: FileText, title: "Read", body: "The document is parsed and split into passages, ready for the model." },
  { icon: BrainCircuit, title: "Understand", body: "A language model turns each passage into an embedding: a numeric fingerprint of what it means, not just the words it uses." },
  { icon: Search, title: "Compare", body: "Each passage is matched against the most similar passages in documents submitted before it, using a vector database." },
  { icon: Gauge, title: "Report", body: "Passages at or above the instructor's threshold count as matches. The score is the share of the document that matches earlier work." },
];

const INNOVATIONS = [
  { icon: Sparkles, title: "AI that reads for meaning", body: "Rewording, synonyms and reordered sentences don't hide copied ideas, because passages are compared by meaning." },
  { icon: ShieldCheck, title: "Private AI, on your servers", body: "The language model runs inside the system itself. No student work is sent to an outside AI service." },
  { icon: Lock, title: "Closed-environment detection", body: "Submissions are compared against the institution's own documents, not external databases or the internet." },
  { icon: Repeat, title: "Self-growing repository", body: "Every submission joins the local repository, so detection gets stronger as the system is used." },
  { icon: Server, title: "Lightweight and self-hosted", body: "Runs on a school's own servers and is reached over the school's network." },
];

const KEYWORDS = [
  "Artificial Intelligence", "Plagiarism Detection", "Academic Integrity", "Semantic Similarity", "Sentence Embeddings",
  "Vector Database", "Nearest Neighbor", "Cosine Similarity", "Natural Language Processing", "Web-Based Platform",
  "Role-Based Access Control", "Document Management", "Text Extraction", "Python", "Internal Repository",
];

/* Names and roles only; contact details from the project plan stay out of the app. */
const TEAM = [
  { name: "Michael Kiirya Naita", role: "Project Manager · Software Designer" },
  { name: "Saif Al Qudah", role: "Security & Performance Analyst" },
];

const initials = (name: string) => name.split(" ").filter(Boolean).map(w => w[0]).slice(0, 2).join("").toUpperCase();

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h3 className="text-[11px] font-semibold tracking-[.07em] text-ink-tertiary uppercase">{title}</h3>
      {children}
    </section>
  );
}

export function AboutAisDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[92svh] overflow-y-auto p-8 sm:max-w-4xl">
        <DialogHeader className="gap-3">
          {/* The full logo already reads "Academic Integrity System"; the title stays for screen readers. */}
          <img className="block h-20 w-auto self-start" src="/logo_full.png" alt="" />
          <DialogTitle className="sr-only">About AIS</DialogTitle>
          <Badge variant="secondary" className="gap-1.5 self-start bg-green-bg text-green-fg">
            <Sparkles className="size-3.5" /> AI-powered
          </Badge>
          <DialogDescription className="text-[15px] leading-relaxed">
            AI-powered plagiarism detection for academic institutions. AIS reads for meaning, so paraphrasing
            doesn&apos;t hide copying. Open-source, self-hosted, and private by design.
          </DialogDescription>
        </DialogHeader>

        <Tabs defaultValue="overview">
          <TabsList className="w-full">
            <TabsTrigger value="overview">Overview</TabsTrigger>
            <TabsTrigger value="ai">How the AI works</TabsTrigger>
            <TabsTrigger value="why">Why AIS</TabsTrigger>
            <TabsTrigger value="team">Team</TabsTrigger>
          </TabsList>

          {/* min-h keeps the dialog from jumping in size when switching tabs */}
          <TabsContent value="overview" className="grid min-h-[460px] content-start gap-7 pt-5">
            <Section title="Our mission">
              <p className="leading-relaxed text-ink">
                Plagiarism, using or copying someone else&apos;s work, ideas or results without citing them, undermines
                the trust that learning depends on. AIS helps institutions protect that trust with AI-powered plagiarism
                detection they run themselves, so they rely less on third-party services and keep full control of
                their data.
              </p>
            </Section>
            <Section title="What it does">
              <ul className="grid gap-1.5">
                {CAPABILITIES.map(c => (
                  <li key={c} className="flex gap-2.5 text-ink">
                    <Check className="mt-0.5 size-4 shrink-0 text-green-fg" />
                    <span>{c}</span>
                  </li>
                ))}
              </ul>
            </Section>
            <Section title="Where it looks">
              <p className="leading-relaxed text-ink">
                AIS keeps a local repository built from user submissions and uses it as the source for similarity
                checks. That sets it apart from commercial tools, which compare work against external databases and
                internet sources.
              </p>
            </Section>
          </TabsContent>

          <TabsContent value="ai" className="grid min-h-[460px] content-start gap-7 pt-5">
            <Section title="From submission to report">
              <ol className="grid gap-2.5 sm:grid-cols-2">
                {STEPS.map(({ icon: Icon, title, body }, i) => (
                  <li key={title} className="flex gap-3 rounded-xl border border-line p-3">
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-green-bg text-green-fg">
                      <Icon className="size-[18px]" />
                    </span>
                    <div className="min-w-0">
                      <div className="font-semibold text-ink"><span className="text-ink-tertiary tabular-nums">{i + 1}.</span> {title}</div>
                      <p className="mt-0.5 text-[13px] leading-relaxed text-ink-secondary">{body}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </Section>
            <Section title="Why meaning matters">
              <p className="leading-relaxed text-ink">
                Word-matching tools are fooled by a thesaurus. Because AIS compares what passages mean, &ldquo;the
                results were significant&rdquo; and &ldquo;the findings proved meaningful&rdquo; land close together,
                so reworded copying still shows up in the report.
              </p>
            </Section>
            <section className="flex gap-3 rounded-2xl bg-gray-bg p-4">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-white text-ink-secondary">
                <UserCheck className="size-[18px]" />
              </span>
              <div className="min-w-0">
                <div className="font-semibold text-ink">People make the call</div>
                <p className="mt-0.5 text-[13px] leading-relaxed text-ink-secondary">
                  AIS flags similarity and shows its evidence; it doesn&apos;t decide what counts as plagiarism.
                  Instructors set the threshold, review the matched passages, and judge each case.
                </p>
              </div>
            </section>
            <p className="flex items-start gap-2 text-xs leading-relaxed text-ink-tertiary">
              <Info className="mt-px size-3.5 shrink-0" />
              AIS detects similarity to earlier submissions. It does not detect text written by AI tools such as chatbots.
            </p>
          </TabsContent>

          <TabsContent value="why" className="grid min-h-[460px] content-start gap-7 pt-5">
            <Section title="The problem">
              <p className="leading-relaxed text-ink">
                Commercial plagiarism platforms are built for large-scale deployment and charge high ongoing
                subscription fees. Schools on small budgets in many parts of the world are often priced out. AIS
                tackles this directly: a fully functional, portable system that deploys entirely on a school&apos;s
                own infrastructure.
              </p>
            </Section>
            <Section title="What makes it different">
              <ul className="grid gap-2.5">
                {INNOVATIONS.map(({ icon: Icon, title, body }) => (
                  <li key={title} className="flex gap-3 rounded-xl border border-line p-3">
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-green-bg text-green-fg">
                      <Icon className="size-[18px]" />
                    </span>
                    <div className="min-w-0">
                      <div className="font-semibold text-ink">{title}</div>
                      <p className="mt-0.5 text-[13px] leading-relaxed text-ink-secondary">{body}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </Section>
            <Section title="Key topics">
              <div className="flex flex-wrap gap-1.5">
                {KEYWORDS.map(k => <Badge key={k} variant="secondary">{k}</Badge>)}
              </div>
            </Section>
          </TabsContent>

          <TabsContent value="team" className="grid min-h-[460px] content-start gap-7 pt-5">
            <Section title="Built by">
              <ul className="grid gap-2 sm:grid-cols-2">
                {TEAM.map(m => (
                  <li key={m.name} className="flex items-center gap-3 rounded-xl border border-line p-3">
                    <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-gray-bg text-xs font-bold text-ink-secondary">
                      {initials(m.name)}
                    </span>
                    <div className="min-w-0">
                      <div className="truncate font-semibold text-ink">{m.name}</div>
                      <div className="text-xs text-ink-tertiary">{m.role}</div>
                    </div>
                  </li>
                ))}
              </ul>
            </Section>

            <section className="grid gap-3 rounded-2xl bg-green-bg p-4">
              <div className="flex items-start gap-3.5">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-green-fg text-white">
                  <GraduationCap className="size-5" />
                </span>
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold tracking-[.07em] text-green-fg uppercase">Supervised by</div>
                  <div className="mt-0.5 font-display text-xl font-medium text-ink">Prof. Dr. Önsen Toygar</div>
                  <p className="mt-1 text-[13px] leading-relaxed text-ink-secondary">
                    Thank you for guiding this project from first idea to working system.
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-3.5 border-t border-green-fg/15 pt-3">
                <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-white text-green-fg">
                  <Lightbulb className="size-5" />
                </span>
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold tracking-[.07em] text-green-fg uppercase">Project proposed by</div>
                  <div className="mt-0.5 font-display text-xl font-medium text-ink">Prof. Dr. Omar Ramadan</div>
                </div>
              </div>
            </section>

            <p className="flex items-center gap-2 text-xs text-ink-tertiary">
              <Building2 className="size-3.5" />
              Computer Engineering Department · CMPE / CMSE / BLGM 405 · Spring 2025/2026
            </p>
          </TabsContent>
        </Tabs>

        <DialogFooter>
          <DialogClose render={<Button variant="outline" />}>Close</DialogClose>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
