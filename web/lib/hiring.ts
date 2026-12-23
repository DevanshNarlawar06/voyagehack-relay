// Words and small rules shared by the hiring screens.
import type { Tone } from "@/components/ui";
import type { ApplicantPage, HiringStage, Importance } from "@/lib/types";

export const STAGES: Record<HiringStage, { label: string; tone: Tone; person: "hr" | "manager" | null }> = {
  reading: { label: "Reading the resume", tone: "accent", person: null },
  shortlist: { label: "Ready to shortlist", tone: "turn", person: "hr" },
  interview: { label: "Interviewing", tone: "turn", person: "manager" },
  final_choice: { label: "Final choice", tone: "turn", person: "manager" },
  offer: { label: "Prepare the offer", tone: "turn", person: "hr" },
  offer_sent: { label: "Offer sent for approval", tone: "good", person: null },
  declined: { label: "Not going ahead", tone: "neutral", person: null },
  stuck: { label: "Stopped, needs a look", tone: "bad", person: "hr" },
};

/** Stages where someone is still being considered. */
export const isOpen = (stage: HiringStage) => stage !== "declined" && stage !== "offer_sent";

export const WEIGHTS: Record<Importance, number> = { high: 3, medium: 2, low: 1 };
const LEVELS = { clear: 1, some: 0.5, none: 0 };

/** The sum behind a score, shown so anyone can check it. The server's score is the one used. */
export function pointsOf(proof: ApplicantPage["proof"][number]): { got: number; of: number } {
  const of = WEIGHTS[proof.importance];
  return { got: of * LEVELS[proof.level], of };
}

/** What the reader is asked to do on an applicant's page, from the stage they are at. */
export type Ask = "shortlist" | "interview" | "final_choice";

export const askOf = (stage: HiringStage): Ask | null =>
  stage === "shortlist" || stage === "interview" || stage === "final_choice" ? stage : null;

const OPTION_WORDS: Record<string, string> = {
  shortlist: "Yes, meet them",
  choose: "Yes, hire them",
  reject: "No",
  yes: "Would hire",
  no: "Would not hire",
  not_sure: "Not sure",
};

export const optionWords = (option: string) => OPTION_WORDS[option] ?? option;
