import { Indicator } from "../services/api";

export default function RegisterPage({ indicators }: { indicators: Indicator[] }) {
  return (
    <section>
      <h2>Indicator register</h2>
      <p>Residents report one of these signs by USSD, WhatsApp, or a focal person.</p>
      <div className="register-list">
        {indicators.map((indicator) => (
          <article key={indicator.code}>
            <p className="eyebrow">{indicator.category}</p>
            <h3>{indicator.name_en}</h3>
            <p className="shona">{indicator.name_sn}</p>
            <p>{indicator.meaning_en}</p>
            <p className="shona">{indicator.meaning_sn}</p>
            <p className="code">
              {indicator.code} · {indicator.season}
            </p>
          </article>
        ))}
      </div>
    </section>
  );
}
