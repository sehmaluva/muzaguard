import { Indicator } from "../services/api";

const CATEGORY_LABELS: Record<string, string> = {
  insects: "Insects",
  plants: "Plant phenology",
  animals: "Animals",
  weather: "Weather",
  cosmological: "Cosmological signs",
};

function categoryLabel(category: string) {
  return CATEGORY_LABELS[category] ?? category;
}

export default function RegisterPage({ indicators }: { indicators: Indicator[] }) {
  return (
    <section className="register">
      <p className="quiet lead">
        Residents report one of these signs by USSD or WhatsApp after an admin grants IKS provider status.
      </p>
      <div className="register-list">
        {indicators.map((indicator) => (
          <article className="sign-card" key={indicator.code}>
            <div className="sign-top">
              <span className="chip quiet-chip">{categoryLabel(indicator.category)}</span>
              <span className="mono tag">{indicator.code}</span>
            </div>
            <h3>{indicator.name_en}</h3>
            <p className="message-sn">{indicator.name_sn}</p>
            <p>{indicator.meaning_en}</p>
            <p className="quiet">{indicator.meaning_sn}</p>
            <p className="season">{indicator.season}</p>
          </article>
        ))}
      </div>
    </section>
  );
}
