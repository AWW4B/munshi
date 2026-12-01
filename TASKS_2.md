# Hardening and agent request, 2026-12-01 (owner's words, never edit)

hide all endpoints, paths, from frontend, use a 12 character code for each endpoint instead of exposing real paths to frontend, set a limit to inputing username or password characters so user's can't input large names or pass like 1 GB and server crashes from hashing them, all sensitive info that can be viewed as public users should be hidden, 
find a latest and good research paper on harness which focus on optimizing agents, saving api costs, apply cache which maximizes hit %, overall goal is to save cost, and latency of each step on agent's end. Optimize code using ponytail where can be applied, optimize code flow to fit in requried ram conditions i.e 2 gb ddr3 or if not possible, just minimize it without affecting performance, use proper transaction controls, 
Fix features which are listed in not working, ask questions if needed. ensure proper memory layers for agent i.e episodic, procedural etc. 
agent latency, TTFS prioritizes whole app experience. 
update the roles in database for applications, use proper hierarchy, ensure it works for all users i.e 1 shop owner, multiple shop owners, business owners etc. security features must ensure latency isn't effected or kept at minimum.

## Owner's answers (2026-12-01)
- 12-character codes: "I'm not familiar with security terms, But I've heard that we need to control what's displayed
  on frontend and its not enough info for an attacker to take advantage of." So: build codes AND stop showing anything
  useful to an attacker (error details, server headers, API docs, public shop list, who exists).
- Roles: Business Owner on top (first account), creates Shop Owners; Shop Owners create Managers and Cashiers.
- Build: Owner password recovery code, Owner web dashboard (encrypted, server only forwards), paid online ledger
  reader (through the existing OpenAI proxy). Also the smaller NOT_WORKING items (exchange, customer discount,
  product description, ...).
