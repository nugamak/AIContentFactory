import { copy, type Language } from "./copy";
import preview from "./review-preview.webp";

type Text = Record<Language, string>;
type Asset = {
  origin: string;
  rights: string;
  alt: Text;
  caption: Text;
};

export const review = {
  type: "image",
  path: preview,
  origin: "Factory / Review · Tavi · S1",
  rights: "Existing Factory landing screenshot",
  alt: { ru: copy.ru.gallery.alt, en: copy.en.gallery.alt },
  caption: { ru: copy.ru.gallery.note, en: copy.en.gallery.note },
} satisfies Asset & { type: "image"; path: string };

type Local = `/landing/media/${string}`;
type Footage = {
  poster: `${Local}.webp`;
  video?: `${Local}.mp4`;
};
export type Backdrop = Asset & Footage & {
  type: "background";
  mobile?: Footage;
};
export type Example = Asset & {
  type: "video";
  poster: `${Local}.webp`;
  video: `${Local}.mp4`;
  tracks: Record<Language, `${Local}.vtt`>;
};

// Opt in only after checking the local files, captions, provenance and release rights.
// public/landing/media/{hero-loop,pipeline-story,demo-factory}.mp4, companion
// hero-poster.webp, pipeline-poster.webp, demo-factory-poster.webp and gallery/*.
// Optional 9:16 mobile composition and workflow-stage-1.webp … workflow-stage-4.webp.
// Unapproved slots must stay empty. The page never probes for missing assets.
export const approved: {
  hero?: Backdrop;
  pipeline?: Backdrop;
  stages?: [Backdrop, Backdrop, Backdrop, Backdrop];
  demo?: Example;
  gallery: Example[];
} = { gallery: [] };
