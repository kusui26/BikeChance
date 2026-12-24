import Link from "next/link";
import { DataCredits } from "@/app/_components/data-credits";
import { BrowserShot, PhoneShot } from "@/app/_components/phone-shot";
import { SiteHeader } from "@/app/_components/site-header";
import { SiteLinks } from "@/app/_components/site-links";
import { StoreLink, StoreNote } from "@/app/_components/store-link";
import styles from "@/app/_components/site.module.css";
import { WebLink } from "@/app/_components/web-link";
import {
  FACTS,
  FEATURES,
  HERO,
  NOT_OFFICIAL,
  SHOTS,
  WEB_BAND,
  type Feature,
} from "@/lib/site/landing";

const Home = () => (
  <main className={styles.page}>
    <SiteHeader />
    <Hero />
    <Features />
    <WebBand />
    <Facts />
    <div className={styles.text}>
      <p className={styles.note}>{NOT_OFFICIAL}</p>
      <DataCredits />
      <SiteLinks />
    </div>
  </main>
);

const Hero = () => (
  <section className={styles.hero}>
    <div>
      <h1 className={styles.heroTitle}>{HERO.title}</h1>
      <p className={styles.heroLead}>{HERO.lead}</p>
      <div className={styles.actions}>
        <StoreLink />
        <WebLink />
        <Link href="/guide">使い方を見る</Link>
      </div>
      <StoreNote />
    </div>
    <div className={styles.heroShots}>
      <div className={styles.heroMap}>
        <PhoneShot shot={SHOTS.map} />
      </div>
      <PhoneShot shot={SHOTS.port} eager />
    </div>
  </section>
);

const Features = () => (
  <section aria-label="できること" className={styles.features}>
    {FEATURES.map((feature) => (
      <FeatureView key={feature.heading} feature={feature} />
    ))}
  </section>
);

const FeatureView = ({ feature }: { readonly feature: Feature }) => (
  <article className={styles.feature}>
    <h2 className={styles.featureTitle}>{feature.heading}</h2>
    <p className={styles.featureText}>{feature.text}</p>
    <PhoneShot shot={feature.shot} />
  </article>
);

const WebBand = () => (
  <section className={styles.webBand}>
    <div>
      <h2 className={styles.featureTitle}>{WEB_BAND.heading}</h2>
      <p className={styles.featureText}>{WEB_BAND.text}</p>
      <WebLink />
    </div>
    <BrowserShot />
  </section>
);

const Facts = () => (
  <ul className={styles.facts}>
    {FACTS.map((fact) => (
      <li key={fact.value} className={styles.fact}>
        <strong className={styles.factValue}>{fact.value}</strong>
        {fact.note}
      </li>
    ))}
  </ul>
);

export default Home;
