import { useEffect, useRef } from "react";

/** Rare actions of a row, one press away so they are never one slip away. */
export function RowMenu({ label = "More actions", text = "More", children }) {
  const menu = useRef(null);
  useEffect(() => {
    // a press anywhere but the menu's own handle, including on an action, closes it
    const close = (event) => {
      if (menu.current?.open && !menu.current.querySelector("summary").contains(event.target)) menu.current.open = false;
    };
    document.addEventListener("click", close, true);
    return () => document.removeEventListener("click", close, true);
  }, []);
  return (
    <details className="row-menu" ref={menu} onClick={(event) => event.stopPropagation()}>
      <summary aria-label={label}>{text}</summary>
      <div className="row-menu__list">{children}</div>
    </details>
  );
}
