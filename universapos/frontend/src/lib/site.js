/** Website origin. The desktop shell injects it; in a browser links stay relative. */
export const SITE = globalThis.window?.__POS_SITE__ ?? "";

/** True in the desktop app running its own server on the Shop PC. */
export const LOCAL_SHOP = Boolean(globalThis.window?.__POS_LOCAL__);
