import { SitePage } from "../../components/site/SiteParts";

/** A work page: the site header, one column, the footer. */
export function SiteShell({ title, children, wide }) {
  return (
    <SitePage wide={wide}>
      {title && <h1>{title}</h1>}
      {children}
    </SitePage>
  );
}
