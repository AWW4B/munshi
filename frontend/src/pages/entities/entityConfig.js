/**
 * Field/form configuration for the fixed core entities.
 * `readonlyOnEdit` marks columns the API controls (e.g. stock moves only
 * through sales, purchases and adjustments — never direct edits).
 */
export const ENTITIES = {
  categories: {
    title: "Categories",
    singular: "Category",
    add: "Add category",
    noCustomFields: true,
    columns: [{ key: "name", label: "Name" }],
    formFields: [{ key: "name", label: "Name", type: "text" }],
  },
  products: {
    title: "Products",
    add: "Add product",
    columns: [
      { key: "name", label: "Name" },
      { key: "barcode", label: "Barcode" },
      { key: "sale_price", label: "Price", kind: "money" },
      { key: "stock_qty", label: "Stock" },
    ],
    formFields: [
      { key: "name", label: "Name", type: "text" },
      { key: "sku", label: "SKU", type: "text" },
      { key: "barcode", label: "Barcode", type: "text" },
      { key: "category_id", label: "Category", type: "ref", ref: "categories" },
      { key: "unit_id", label: "Unit", type: "ref", ref: "units" },
      { key: "cost_price", label: "Cost price", type: "number" },
      { key: "sale_price", label: "Sale price", type: "number" },
      { key: "tax_percent", label: "Tax %", type: "number" },
      { key: "stock_qty", label: "Opening stock", type: "number", createOnly: true },
      { key: "min_stock", label: "Low-stock alert at", type: "number" },
      { key: "description", label: "Description", type: "textarea" },
    ],
  },
  customers: {
    title: "Customers",
    add: "Add customer",
    columns: [
      { key: "name", label: "Name" },
      { key: "phone", label: "Phone" },
      { key: "balance", label: "Balance", kind: "money" },
    ],
    formFields: [
      { key: "name", label: "Name", type: "text" },
      { key: "phone", label: "Phone", type: "text" },
      { key: "email", label: "Email", type: "text" },
      { key: "tax_number", label: "Tax number", type: "text" },
      { key: "address", label: "Address", type: "textarea" },
      { key: "credit_limit", label: "Credit limit (0 = none)", type: "number", staffOnly: true },
      { key: "discount_percent", label: "Discount % on every sale", type: "number", staffOnly: true },
    ],
  },
  suppliers: {
    title: "Suppliers",
    add: "Add supplier",
    columns: [
      { key: "name", label: "Name" },
      { key: "phone", label: "Phone" },
      { key: "balance", label: "Balance", kind: "money" },
    ],
    formFields: [
      { key: "name", label: "Name", type: "text" },
      { key: "phone", label: "Phone", type: "text" },
      { key: "email", label: "Email", type: "text" },
      { key: "address", label: "Address", type: "textarea" },
    ],
  },
};

/** Build the request payload from form state for a given entity. */
export function buildEntityPayload(entityKey, formState, customValues, isEdit = false) {
  const payload = {};
  for (const field of ENTITIES[entityKey].formFields) {
    if (field.createOnly && isEdit) continue;
    const value = formState[field.key];
    // An empty picker means "none": the API rejects "" as a foreign key.
    if (value !== undefined) payload[field.key] = field.type === "ref" && value === "" ? null : value;
    if (["credit_limit", "discount_percent"].includes(field.key) && value === "") payload[field.key] = 0;
  }
  if (Object.keys(customValues ?? {}).length > 0) {
    payload.custom = customValues;
  }
  return payload;
}
