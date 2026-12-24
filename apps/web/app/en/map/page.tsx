import type { Metadata, Viewport } from "next";
import { MapApp } from "@/app/_map/map-app";
import { MAP_METADATA, MAP_VIEWPORT } from "@/lib/map/page-meta";
import { readContactEmail } from "@/lib/site/contact";

export const metadata: Metadata = MAP_METADATA.en;
export const viewport: Viewport = MAP_VIEWPORT;

/** Web アプリ（英語。D-61）。 */
const EnglishMapPage = () => <MapApp lang="en" contact_email={readContactEmail(process.env)} />;

export default EnglishMapPage;
