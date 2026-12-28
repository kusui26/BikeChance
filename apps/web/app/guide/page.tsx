import type { Metadata } from "next";
import Link from "next/link";
import { DataCredits } from "@/app/_components/data-credits";
import { BrowserShot, PhoneShot } from "@/app/_components/phone-shot";
import { SiteHeader } from "@/app/_components/site-header";
import { SiteLinks } from "@/app/_components/site-links";
import { StoreLink, StoreNote } from "@/app/_components/store-link";
import styles from "@/app/_components/site.module.css";
import { SectionView } from "@/app/_components/text-page";
import { WebLink } from "@/app/_components/web-link";
import {
  GUIDE_ENGLISH,
  GUIDE_LEAD,
  GUIDE_STEPS,
  GUIDE_WEB,
  type Band,
  type GuideStep,
} from "@/lib/site/guide";
import { GUIDE_FAQ } from "@/lib/site/support";

/** 使い方（D-60）。応募のマニュアルの URL にもする。 */
export const metadata: Metadata = {
  title: "使い方",
  description: "BikeChance の使い方。着く時刻を選んで、借りられる・返せる確率を見る手順。",
};

const GuidePage = () => (
  <main className={styles.page}>
    <SiteHeader />
    <Intro />
    <ol className={styles.steps}>
      {GUIDE_STEPS.map((step) => (
        <StepView key={step.heading} step={step} />
      ))}
    </ol>
    <Web />
    <div className={styles.closing}>
      {GUIDE_FAQ.map((section) => (
        <SectionView key={section.heading} section={section} level={2} />
      ))}
      <p>
        ほかの質問は<Link href="/support">サポート</Link>にあります。
      </p>
      <English />
      <DataCredits />
      <SiteLinks />
    </div>
  </main>
);

const Intro = () => (
  <div className={styles.intro}>
    <h1 className={styles.heroTitle}>使い方</h1>
    {GUIDE_LEAD.map((line) => (
      <p key={line}>{line}</p>
    ))}
    <div className={styles.actions}>
      <StoreLink />
    </div>
    <StoreNote />
  </div>
);

const StepView = ({ step }: { readonly step: GuideStep }) => (
  <li className={styles.step}>
    <div>
      <h2 className={styles.stepTitle}>{step.heading}</h2>
      {step.paragraphs.map((line) => (
        <p key={line}>{line}</p>
      ))}
      {step.bands === undefined ? null : <Bands bands={step.bands} />}
    </div>
    {step.shot === undefined ? null : <PhoneShot shot={step.shot} />}
  </li>
);

const Web = () => (
  <section className={styles.webBand}>
    <div>
      <h2 className={styles.stepHeading}>{GUIDE_WEB.heading}</h2>
      {GUIDE_WEB.paragraphs.map((line) => (
        <p key={line}>{line}</p>
      ))}
      <WebLink />
    </div>
    <BrowserShot />
  </section>
);

const Bands = ({ bands }: { readonly bands: readonly Band[] }) => (
  <ul className={styles.bands}>
    {bands.map((band) => (
      <li key={band.name} className={styles.band}>
        <span className={styles.dot} style={{ background: band.color }} aria-hidden="true" />
        {band.name}：{band.meaning}
      </li>
    ))}
  </ul>
);

const English = () => (
  <section lang="en">
    <h2>{GUIDE_ENGLISH.heading}</h2>
    {GUIDE_ENGLISH.paragraphs.map((line) => (
      <p key={line}>{line}</p>
    ))}
    <p>
      <WebLink lang="en" />
    </p>
    <h3>{GUIDE_ENGLISH.app_heading}</h3>
    <ol>
      {GUIDE_ENGLISH.steps.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ol>
  </section>
);

export default GuidePage;
