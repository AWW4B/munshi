/** Convert designer row state into the API's field payload. */
export function serializeField(field) {
  const settings = {};
  if (field.required) settings.required = 1;
  if (field.unique) settings.unique = 1;
  if (field.searchable) settings.searchable = 1;
  if (field.ftype === "dropdown") {
    settings.choices = field.choices.split("\n").map((s) => s.trim()).filter(Boolean);
    const transitions = {};
    for (const line of (field.workflow || "").split("\n")) {
      const [from, tos] = line.split(">");
      const targets = (tos ?? "").split(",").map((s) => s.trim()).filter(Boolean);
      if (from?.trim() && targets.length) transitions[from.trim()] = targets;
    }
    const roles = field.workflowRoles ?? [];
    if (Object.keys(transitions).length || roles.length) {
      settings.workflow = { transitions, ...(roles.length ? { approval_roles: roles } : {}) };
    }
  }
  if (field.ftype === "relation" || field.ftype === "relation_multi") {
    settings.target = field.target;
  }
  if (field.perms && Object.keys(field.perms).length) settings.perms = field.perms;
  return { name: field.name.trim(), ftype: field.ftype, settings };
}
