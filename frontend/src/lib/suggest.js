/** One thing worth asking on each screen. They are how-to questions, so they work without internet. */
const BY_PAGE = {
  "/dashboard": ["aaj ki sale kitni hai?", "What are today's sales?"],
  "/pos": ["udhaar kaise dein?", "How do I give udhaar?"],
  "/sales": ["sale ki wapsi kaise karein?", "How do I take back damaged goods?"],
  "/products": ["nayi product kaise dalein?", "How do I add a product?"],
  "/purchases": ["khareedari kaise likhein?", "How do I record a purchase?"],
  "/suppliers": ["supplier ko paise kaise dein?", "How do I pay a supplier?"],
  "/stock": ["stock theek kaise karein?", "How do I correct stock?"],
  "/customers": ["gahak se wasool kaise karein?", "How do I receive udhaar money?"],
  "/cash": ["shift band kaise karein?", "How do I close my shift?"],
  "/expenses": ["kharcha kaise likhein?", "How do I add an expense?"],
  "/income": ["doosri aamdani kaise likhein?", "How do I add other income?"],
  "/reports": ["munafa kahan dekhein?", "How do I see my profit?"],
  "/analytics": ["reorder kahan dekhein?", "How do I see what to reorder?"],
  "/settings": ["dukan ka naam kaise badlein?", "How do I change the shop name?"],
  "/users": ["naya cashier kaise banayein?", "How do I add a cashier?"],
  "/phones": ["phone kaise jorein?", "How do I pair my phone?"],
  "/backups": ["backup kaise lein?", "How do I take a backup?"],
};

/** [Roman Urdu, English] for the screen being looked at. */
export const suggestion = (path) => BY_PAGE["/" + String(path).split("/")[1]] ?? BY_PAGE["/dashboard"];
export const SUGGESTED = Object.values(BY_PAGE);
