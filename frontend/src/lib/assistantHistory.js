/** The conversation survives moving between screens; it is memory only and cleared at sign-out. */
const byUser = new Map();

export const readHistory = (userId) => byUser.get(userId) ?? [];
export const writeHistory = (userId, messages) => byUser.set(userId, messages.slice(-60));
export const clearAssistantHistory = () => byUser.clear();
