import { DeckPlayer } from "@/components/deck/DeckPlayer";
import { PageMeta } from "@/components/seo/PageMeta";
import { pitchSlides } from "./pitch/slides";
import "@/components/plan/plan.css";
import "./pitch/pitch.css";

/** Investor deck. Figures and sources come from src/data/plan, shared with /business-plan. */
export default function PitchDeck() {
  return (
    <>
      <PageMeta
        title="OpenEye Pitch Deck"
        description="OpenEye's pitch deck: measurable sight for AI agents and robots. Problem, product, market, competition, projections and funding plan, with sources."
        path="/pitch-deck"
        noindex
      />
      <DeckPlayer slides={pitchSlides} pdfHref="/downloads/openeye-pitch-deck.pdf" printable className="pd-stage" />
    </>
  );
}
