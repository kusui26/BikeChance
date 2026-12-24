import type { Metadata, Viewport } from "next";
import { MapApp } from "@/app/_map/map-app";
import { MAP_METADATA, MAP_VIEWPORT } from "@/lib/map/page-meta";
import { readContactEmail } from "@/lib/site/contact";

export const metadata: Metadata = MAP_METADATA.ja;
export const viewport: Viewport = MAP_VIEWPORT;

/** Web アプリ（日本語。D-61）。ページは静的で、予測はブラウザが `/v1` から読む。 */
const MapPage = () => <MapApp lang="ja" contact_email={readContactEmail(process.env)} />;

export default MapPage;
