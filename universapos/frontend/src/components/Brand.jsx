import light from "../assets/brand/tezkhata-light.webp";
import dark from "../assets/brand/tezkhata-dark.webp";
import "../styles/brand.css";

/**
 * The Tez Khata wordmark, transparent so it sits on any background. Both colourings are on the page; the stylesheet shows the
 * one that suits the surface (the dark one on dark sections and in the website's dark look).
 */
export function Brand({ height = 30, onDark = false }) {
  const width = Math.round(height * 5);
  return (
    <span className={`brand-logo${onDark ? " brand-logo--on-dark" : ""}`} role="img" aria-label="Tez Khata">
      <img className="brand-logo__light" src={light} alt="" width={width} height={height} decoding="async" />
      <img className="brand-logo__dark" src={dark} alt="" width={width} height={height} decoding="async" />
    </span>
  );
}
