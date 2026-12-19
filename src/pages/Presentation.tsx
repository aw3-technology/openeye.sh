import { DeckPlayer } from "@/components/deck/DeckPlayer";
import { PageMeta } from "@/components/seo/PageMeta";
import { slides } from "./slides";

/** Product overview deck. The investor deck is at /pitch-deck. */
export default function Presentation() {
  return (
    <>
      <PageMeta
        title="OpenEye Product Overview Deck"
        description="Twelve slides on what OpenEye does: models, architecture, safety, the agentic loop, and deployment."
        path="/presentation"
      />
      <DeckPlayer slides={slides} />
    </>
  );
}
