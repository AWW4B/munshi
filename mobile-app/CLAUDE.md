# Module: mobile-app

Android app: pairs with the shop computer, finds it, opens its phone screen.

Work only inside this module unless the task changes something it shares with another one (see `CLAUDE.md` on `main`).

- Build: `npm install && npx cap sync android && cd android && ./gradlew assembleRelease`.
- The shop screen is served by the computer: change it in `universapos/app/mobile`.
- Pairing and discovery messages must match `universapos/app/phones.py`.
