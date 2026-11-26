/** Website origin. The desktop shell injects it; in a browser links stay relative. */
export const SITE = globalThis.window?.__POS_SERVER__ ?? "";
