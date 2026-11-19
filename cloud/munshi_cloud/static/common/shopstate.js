// What "the shop computer is offline" means depends on where you are looking from.
//   on the shop computer itself (the desktop app) it can never mean the internet: this PC is the shop computer, so it means no POS data is connected to Munshi yet;
//   on a phone or a browser it means the shop computer cannot be reached.
import { clientKind } from "/common/client.js";
import { t } from "/common/i18n.js";

export const onShopPc = () => clientKind() === "desktop";

export const shopLink = {
  short: (online) => (onShopPc() ? (online ? t("POS connected") : t("POS not connected")) : (online ? t("Shop computer connected") : t("Shop computer offline"))),
  banner: () => (onShopPc()
    ? t("Your POS is not connected yet. Sales, stock and POS figures cannot be read until you connect it.")
    : t("Your shop computer is offline. Sales, stock and POS figures cannot be read until it is on and connected.")),
  note: () => (onShopPc()
    ? t("Your POS is not connected, so this shows only what was recorded in Munshi. POS sales will appear once it is connected.")
    : t("Your shop computer is offline, so this shows only what was recorded in Munshi. POS sales are missing until it is back.")),
};
